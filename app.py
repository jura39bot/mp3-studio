#!/usr/bin/env python3
"""MP3 Studio — YouTube → MP3 320 kbps, et fusion de deux MP3 avec fondu.

Petite application locale (Flask) qui s'appuie sur yt-dlp et ffmpeg.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from flask import Flask, after_this_request, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
YOUTUBE_RE = re.compile(
    r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/(?:watch\?|shorts/|live/|embed/|)"
)
YTDLP = os.environ.get("YTDLP", "yt-dlp")
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 Mo


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
def _run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    """Lance une commande sans shell et renvoie le résultat."""
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout, check=False
    )


def _cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _error(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


def _human_size(num: int) -> str:
    for unit in ("o", "Ko", "Mo", "Go"):
        if num < 1024 or unit == "Go":
            return f"{num:.1f} {unit}".replace(".0 ", " ") if unit != "o" else f"{num} o"
        num /= 1024  # type: ignore[assignment]
    return f"{num} Go"


# --------------------------------------------------------------------------- #
# Interface
# --------------------------------------------------------------------------- #
@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    """Vérifie que yt-dlp et ffmpeg répondent."""
    ok = {}
    for name, binary in (("yt-dlp", YTDLP), ("ffmpeg", FFMPEG)):
        try:
            res = _run([binary, "-version" if name == "ffmpeg" else "--version"], timeout=15)
            ok[name] = res.returncode == 0
        except FileNotFoundError:
            ok[name] = False
    status = 200 if all(ok.values()) else 503
    return jsonify({"ok": all(ok.values()), "tools": ok}), status


# --------------------------------------------------------------------------- #
# 1) YouTube → MP3 320 kbps
# --------------------------------------------------------------------------- #
@app.post("/api/youtube")
def youtube_to_mp3():
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()
    if not url:
        return _error("Colle un lien YouTube.")
    if not YOUTUBE_RE.match(url):
        return _error("Lien YouTube invalide (youtube.com ou youtu.be attendu).")

    workdir = Path(tempfile.mkdtemp(prefix="ytmp3-"))
    out_tpl = str(workdir / "%(title)s.%(ext)s")
    cmd = [
        YTDLP,
        "--no-warnings",
        "--no-playlist",
        "--js-runtimes", "node",
        "-x",
        "--audio-format", "mp3",
        "--audio-quality", "320K",
        "--embed-thumbnail",
        "--add-metadata",
        "-o", out_tpl,
        url,
    ]
    try:
        res = _run(cmd, timeout=900)
    except FileNotFoundError:
        _cleanup(workdir)
        return _error("yt-dlp introuvable. Installe-le : pip install yt-dlp", 500)
    except subprocess.TimeoutExpired:
        _cleanup(workdir)
        return _error("Le téléchargement a expiré (15 min).", 504)

    files = list(workdir.glob("*.mp3"))
    if res.returncode != 0 or not files:
        err = (res.stderr or res.stdout or "").strip().splitlines()
        tail = " ".join(err[-3:])[:400] if err else "Erreur inconnue."
        _cleanup(workdir)
        return _error(f"Échec yt-dlp : {tail}", 502)

    mp3 = files[0]
    download_name = mp3.name

    @after_this_request
    def _remove(response):
        try:
            _cleanup(workdir)
        except Exception:
            pass
        return response

    return send_file(
        mp3,
        mimetype="audio/mpeg",
        as_attachment=True,
        download_name=download_name,
    )


# --------------------------------------------------------------------------- #
# 2) Fusion de deux MP3 avec fondu enchaîné
# --------------------------------------------------------------------------- #
@app.post("/api/merge")
def merge_mp3():
    if "file1" not in request.files or "file2" not in request.files:
        return _error("Il faut deux fichiers MP3 (file1 et file2).")
    f1 = request.files["file1"]
    f2 = request.files["file2"]
    if not f1.filename or not f2.filename:
        return _error("Sélectionne deux fichiers MP3.")

    try:
        fade = float(request.form.get("fade", "3"))
    except ValueError:
        return _error("Durée de fondu invalide.")
    if not (0.1 <= fade <= 60):
        return _error("Le fondu doit être compris entre 0,1 et 60 secondes.")

    workdir = Path(tempfile.mkdtemp(prefix="mp3merge-"))
    in1 = workdir / "a.mp3"
    in2 = workdir / "b.mp3"
    f1.save(in1)
    f2.save(in2)

    out = workdir / "out.mp3"
    filter_complex = (
        "[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a0];"
        "[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a1];"
        f"[a0][a1]acrossfade=d={fade}:c1=tri:c2=tri[out]"
    )
    cmd = [
        FFMPEG,
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(in1),
        "-i", str(in2),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-c:a", "libmp3lame",
        "-b:a", "320k",
        "-ar", "44100",
        "-id3v2_version", "3",
        str(out),
    ]
    try:
        res = _run(cmd, timeout=600)
    except subprocess.TimeoutExpired:
        _cleanup(workdir)
        return _error("La fusion a expiré.", 504)

    if res.returncode != 0 or not out.exists():
        _cleanup(workdir)
        detail = (res.stderr or "").strip().splitlines()[-1:] or ["Erreur ffmpeg"]
        return _error(f"Échec de la fusion : {detail[0][:300]}", 502)

    # Durée annoncée (utile à l'affichage)
    duration = None
    probe = _run([
        FFPROBE, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(out),
    ], timeout=30)
    if probe.returncode == 0:
        try:
            duration = float(probe.stdout.strip())
        except ValueError:
            duration = None

    base1 = Path(secure_filename(f1.filename) or "titre1").stem
    base2 = Path(secure_filename(f2.filename) or "titre2").stem
    download_name = f"{base1} + {base2} (fondu {fade:g}s).mp3"

    @after_this_request
    def _remove(response):
        try:
            _cleanup(workdir)
        except Exception:
            pass
        return response

    response = send_file(
        out,
        mimetype="audio/mpeg",
        as_attachment=True,
        download_name=download_name,
    )
    if duration is not None:
        response.headers["X-Audio-Duration"] = f"{duration:.3f}"
    return response


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG") == "1"
    app.run(host=host, port=port, debug=debug, threaded=True)
