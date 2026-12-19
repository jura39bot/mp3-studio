# MP3 Studio

Petite application locale pour :

1. **Récupérer la musique d'une vidéo YouTube en MP3 320 kbps** (titre, artiste et pochette intégrés quand YouTube les fournit).
2. **Fusionner deux MP3 en un seul fichier avec un fondu enchaîné** (durée réglable de 0,5 à 12 s, sortie 320 kbps).

Interface web servie en local par Flask ; le travail est fait par **yt-dlp** et **ffmpeg**.


## Prérequis

- Python 3.10+
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (`pip install yt-dlp`)
- [ffmpeg](https://ffmpeg.org/) et ffprobe (paquet `ffmpeg` de ta distribution)

## Installation

```bash
git clone https://github.com/jura39bot/mp3-studio.git
cd mp3-studio
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
pip install yt-dlp
# ffmpeg : sudo apt install ffmpeg
python app.py
```

Ouvre ensuite <http://127.0.0.1:5000>.

Utilise yt-dlp récent (≥ 2026.12) et un runtime JavaScript `node` dans le PATH pour YouTube. Variables d'environnement utiles : `HOST` (défaut `127.0.0.1`), `PORT` (défaut `5000`), `YTDLP`, `FFMPEG`, `FFPROBE` pour pointer vers des binaires particuliers.

## Utilisation

### YouTube → MP3 320 kbps

Colle un lien `youtube.com/watch?v=…`, `youtu.be/…`, Shorts ou Live, clique sur **Convertir**.
Le MP3 arrive dans les téléchargements du navigateur au nom du titre de la vidéo.

### Fusionner deux MP3

Onglet **Fusionner 2 MP3** : choisis (ou dépose) deux fichiers, règle la durée du fondu, clique sur **Fusionner**.
Le résultat est un MP3 320 kbps / 44,1 kHz stéréo où la fin du premier chevauche le début du second.

## API

| Méthode | Route | Corps | Réponse |
|---|---|---|---|
| GET | `/api/health` | — | état de yt-dlp et ffmpeg |
| POST | `/api/youtube` | JSON `{"url": "…"}` | fichier `audio/mpeg` |
| POST | `/api/merge` | multipart `file1`, `file2`, `fade` (secondes) | fichier `audio/mpeg` (en-tête `X-Audio-Duration`) |

Exemple :

```bash
curl -sS -X POST http://127.0.0.1:5000/api/youtube \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/watch?v=..."}' -o musique.mp3

curl -sS -X POST http://127.0.0.1:5000/api/merge \
  -F file1=@a.mp3 -F file2=@b.mp3 -F fade=3 -o fusion.mp3
```

## Tests

```bash
pip install pytest
pytest -q
```

Les tests génèrent deux sons avec ffmpeg, passent par l'API de fusion et vérifient la durée (2 + 2 − 0,5 = 3,5 s) et le débit 320 kbps.

## Notes

- L'app restitue au mieux la qualité de la source : le MP3 est encodé en 320 kbps, mais si la vidéo YouTube ne propose qu'un flux compressé, le résultat ne recrée pas de détail.
- La fusion rééchantillonne en 44,1 kHz stéréo. Les métadonnées des deux titres ne sont pas conservées dans le fichier final.
- Télécharge uniquement des contenus dont tu as le droit de faire une copie privée.

## Licence

MIT — voir [LICENSE](LICENSE).
