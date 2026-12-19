"""Tests de MP3 Studio (fusion + validation de l'API YouTube)."""
from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as mp3studio  # noqa: E402


@pytest.fixture()
def client():
    mp3studio.app.config.update(TESTING=True)
    return mp3studio.app.test_client()


def make_mp3(path: Path, freq: int = 440, seconds: float = 2.0) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
            "-ar", "44100", "-ac", "2", "-b:a", "192k", str(path),
        ],
        check=True,
    )
    return path


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def test_merge_two_mp3_with_crossfade(client, tmp_path):
    a = make_mp3(tmp_path / "a.mp3", 440, 2.0)
    b = make_mp3(tmp_path / "b.mp3", 880, 2.0)

    data = {
        "file1": (io.BytesIO(a.read_bytes()), "titre1.mp3"),
        "file2": (io.BytesIO(b.read_bytes()), "titre2.mp3"),
        "fade": "0.5",
    }
    res = client.post("/api/merge", data=data, content_type="multipart/form-data")
    assert res.status_code == 200, res.get_data(as_text=True)
    assert res.mimetype == "audio/mpeg"

    out = tmp_path / "out.mp3"
    out.write_bytes(res.data)

    # 2 + 2 - 0.5 = 3.5 s environ
    dur = duration(out)
    assert 3.3 <= dur <= 3.7, dur

    # 320 kbps demandé
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=bit_rate",
         "-of", "default=nw=1:nk=1", str(out)],
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()[0]
    assert int(probe) >= 300000, probe


def test_merge_rejects_missing_file(client, tmp_path):
    a = make_mp3(tmp_path / "a.mp3", 440, 1.0)
    res = client.post(
        "/api/merge",
        data={"file1": (io.BytesIO(a.read_bytes()), "a.mp3")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 400
    assert "deux fichiers" in res.get_json()["error"]


def test_merge_rejects_bad_fade(client, tmp_path):
    a = make_mp3(tmp_path / "a.mp3", 440, 1.0)
    b = make_mp3(tmp_path / "b.mp3", 880, 1.0)
    res = client.post(
        "/api/merge",
        data={
            "file1": (io.BytesIO(a.read_bytes()), "a.mp3"),
            "file2": (io.BytesIO(b.read_bytes()), "b.mp3"),
            "fade": "999",
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 400


@pytest.mark.parametrize("url", ["", "https://example.com/video", "https://vimeo.com/123"])
def test_youtube_rejects_bad_url(client, url):
    res = client.post("/api/youtube", json={"url": url})
    assert res.status_code == 400
    assert res.get_json()["ok"] is False


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code in (200, 503)
    assert "tools" in res.get_json()
