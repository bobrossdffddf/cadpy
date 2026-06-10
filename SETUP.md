# ERLC Voice CAD — Python Edition Setup

This replaces the Node.js bot (Discord now requires DAVE voice encryption, which the
Node voice library can't reliably receive audio under — py-cord can). One process,
no separate STT server. Your `.env` from the old bot works with one less variable.

## 1. Stop the old bot

```bash
pkill -f "node src/index.js"
pkill -f uvicorn        # the old STT sidecar is no longer needed
```

## 2. Install

```bash
sudo apt install -y ffmpeg python3-venv
cd ~/CAD-py    # wherever you put this folder
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 3. Configure

Copy your existing `.env` from the old bot folder (or `cp .env.example .env` and fill in).
All variable names are the same; `STT_URL` is no longer used.

```bash
cp ~/CAD/.env .env
```

Piper stays exactly as installed before (`PIPER_BIN`, `PIPER_MODEL` unchanged).

## 4. Run

```bash
.venv/bin/python bot.py
```

First start downloads the Whisper model (~460 MB), then:
`[voice] connected and listening in #your-channel (TTS on)`

Talk in the VC: **"Dispatch, link me as seven adam twelve"**, then **"Dispatch, ten eight."**
Logs show every step: `[voice] captured ...ms` → `[stt] Bob: "..."` → `[cad] parsed: ...`

## 5. Run forever

```bash
sudo cp -r ~/CAD-py /opt/erlc-cad-py
sudo cp /opt/erlc-cad-py/deploy/erlc-cad.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now erlc-cad
journalctl -u erlc-cad -f   # live logs
```

Disable the old services if you had set them up:
`sudo systemctl disable --now erlc-cad-bot erlc-cad-stt 2>/dev/null`

## Voice commands (same as before)

All start with the wake word (default `dispatch`):

| Say | Effect |
|---|---|
| "Dispatch, link me as 7-Adam-12" | Ties your voice to a callsign |
| "Dispatch, 7-Adam-12, show me 10-8" | Unit status |
| "Dispatch, 10-7" | Status for your linked callsign |
| "Dispatch, 7-Adam-12 on scene" / "en route" / "code 4" | Mapped phrases |
| "Dispatch, new call priority 2 robbery at the bank" | Opens a call |
| "Dispatch, attach 7-Adam-12 to call 3" | Assigns unit (10-97) |
| "Dispatch, clear call 3" | Closes the call |
| "Dispatch, BOLO white sedan heading north" | Issues a BOLO |

Spoken replies: "7 Adam 12, acknowledged, 10-8." Edit wording in `cad.py` (the `ack` fields).
10-codes: edit `TEN_CODES` in `config.py`. Recognition vocabulary: `WHISPER_PROMPT` in `config.py`.
