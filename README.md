# YT Converter (New)

YouTube to audio, video and clips. It has a dark themed window and a command line.

## Features

- Formats: MP3, M4A, FLAC, OGG, WAV, MP4, WebM, GIF (short clip, 10 s).
- Paste a link and press Check link to see the thumbnail, title and length.
  Save the largest thumbnail, or copy it.
- Pick parts of a video on a filmstrip. Only those parts are downloaded.
- Cut a local file with the same filmstrip ("Cut a file...").
- Extras: normalise volume, fade in, fade out, speed.
- Presets: Original, Phone ringtone, Podcast, Audiobook, Lossless.
- Size limits: under 10 / 25 / 50 MB for Discord, under 8 MB for email.
  "Auto Discord" always fits files under the Discord limit.
- Subtitles: save SRT or VTT, and burn captions into the video.
- Recent list with one-click "Again".
- Settings: colour schemes, colour wheel for 4 colours (main + sub for
  primary and secondary), 5 backgrounds, gradient direction, flat or
  gradient buttons, top colour bar, download defaults.

## What you need

- Python 3.10 or newer (on Windows, install from python.org and tick "Add Python to PATH").
- The Python packages: `pip install -r requirements.txt` (yt-dlp, static-ffmpeg, pillow).
- ffmpeg: the app looks for `ffmpeg.exe` and `ffprobe.exe` next to the script.
  If they are not there, it uses the ones from the static-ffmpeg package.

## How to run

- Double-click `Run.bat`, or run `python yt_converter.py`.
- Command line: `python yt_converter.py URL --format flac --normalize`
- More options: `python yt_converter.py --help`

Settings and history are saved in `settings.json` and `history.json` next to the app.

## Make an exe (optional, Windows)

```
pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name "YT Converter" ^
  --collect-submodules yt_dlp yt_converter.py
```

## Files

- `yt_converter.py` - window and command line.
- `ytc_core.py` - downloads, ffmpeg work, settings, history.
- `ytc_theme.py` - colours and rounded panel drawing.
- `ytc_widgets.py` - the custom buttons, cards, sliders and timeline.
- `Run.bat`, `requirements.txt`, `.gitignore`.

Only download content you own, that is in the public domain / Creative Commons,
or that you otherwise have permission to download.
