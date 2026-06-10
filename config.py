import os
import sys

from dotenv import load_dotenv

load_dotenv()


def req(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        print(f"Missing required env var: {name}", file=sys.stderr)
        sys.exit(1)
    return v


DISCORD_TOKEN = req("DISCORD_TOKEN")
GUILD_ID = int(req("GUILD_ID"))
DISPATCH_CHANNEL_ID = int(req("DISPATCH_CHANNEL_ID"))
VOICE_CHANNEL_ID = int(req("VOICE_CHANNEL_ID"))

# Piper TTS (leave blank to disable spoken replies)
PIPER_BIN = os.environ.get("PIPER_BIN", "")
PIPER_MODEL = os.environ.get("PIPER_MODEL", "")

# ERLC private server API v2 (leave blank to disable game sync)
ERLC_SERVER_KEY = os.environ.get("ERLC_SERVER_KEY", "")
ERLC_POLL_SECONDS = int(os.environ.get("ERLC_POLL_SECONDS", "20"))

# Voice tuning
WAKE_WORD = os.environ.get("WAKE_WORD", "dispatch").lower()
SILENCE_MS = int(os.environ.get("SILENCE_MS", "900"))
MIN_SEGMENT_MS = int(os.environ.get("MIN_SEGMENT_MS", "400"))
MAX_SEGMENT_MS = int(os.environ.get("MAX_SEGMENT_MS", "30000"))

# Whisper
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small.en")
WHISPER_THREADS = int(os.environ.get("WHISPER_THREADS", "4"))

DB_PATH = os.environ.get("DB_PATH", "./cad.sqlite")

# 10-codes -> human status. Edit to match your community.
TEN_CODES = {
    "10-4": "Acknowledged",
    "10-6": "Busy",
    "10-7": "Out of Service",
    "10-8": "Available",
    "10-11": "Traffic Stop",
    "10-15": "Suspect in Custody",
    "10-19": "Returning to Station",
    "10-23": "On Scene",
    "10-97": "En Route",
}

# Bias Whisper toward radio vocabulary — add your street names / callsigns here.
WHISPER_PROMPT = (
    "Police dispatch radio traffic. Dispatch, this is 7-Adam-12, show me 10-8. "
    "Codes: 10-4, 10-6, 10-7, 10-8, 10-11, 10-15, 10-19, 10-23, 10-97, code 4. "
    "New call priority 2 robbery at the bank. Attach 2-Lincoln-30 to call 5. "
    "Clear call 5. BOLO white sedan heading north on Route 9. Link me as 7-Adam-12."
)
