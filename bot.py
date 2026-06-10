"""ERLC Voice CAD — py-cord edition (DAVE/E2EE compatible).

One process does everything:
  voice receive -> per-user silence segmentation -> strict FIFO queue ->
  faster-whisper (in-process) -> radio parser -> CAD (SQLite) ->
  dispatch embeds + Piper TTS acknowledgements + ERLC v2 game sync.
"""
import asyncio
import io
import os
import subprocess
import tempfile
import time
import wave

import discord

import cad
import config
import db
import erlc
import radio_parser

SAMPLE_RATE = 48000
CHANNELS = 2
BYTES_PER_MS = SAMPLE_RATE * CHANNELS * 2 // 1000
MAX_BYTES = config.MAX_SEGMENT_MS * BYTES_PER_MS

intents = discord.Intents.default()
bot = discord.Bot(intents=intents)

dispatch_channel = None
voice_client: discord.VoiceClient | None = None
current_sink = None
segment_queue: asyncio.Queue = asyncio.Queue()
tts_queue: asyncio.Queue = asyncio.Queue()
whisper_model = None
_started = False

TTS_ENABLED = bool(config.PIPER_BIN and config.PIPER_MODEL)


# ---------- Voice capture: per-user buffers, flushed after silence ----------

class StreamSink(discord.sinks.Sink):
    """Receives decoded 48kHz stereo PCM per user; buffers are flushed by the
    flusher task once a user has been silent for SILENCE_MS."""

    def __init__(self):
        super().__init__()
        self.buffers = {}  # user_id -> {"pcm": bytearray, "last": monotonic}

    def write(self, data, user):
        buf = self.buffers.setdefault(user, {"pcm": bytearray(), "last": time.monotonic()})
        if len(buf["pcm"]) < MAX_BYTES:
            buf["pcm"] += data
        buf["last"] = time.monotonic()

    def cleanup(self):
        self.buffers.clear()


async def flusher():
    """Moves finished utterances into the FIFO queue, in the order speech ended."""
    while True:
        await asyncio.sleep(0.2)
        sink = current_sink
        if sink is None:
            continue
        now = time.monotonic()
        for user_id in list(sink.buffers.keys()):
            buf = sink.buffers[user_id]
            if (now - buf["last"]) * 1000 < config.SILENCE_MS or not buf["pcm"]:
                continue
            pcm = bytes(buf["pcm"])
            del sink.buffers[user_id]
            duration_ms = len(pcm) // BYTES_PER_MS
            if duration_ms < config.MIN_SEGMENT_MS:
                print(f"[voice] discarded {duration_ms}ms segment from {user_id} (too short)")
                continue
            print(f"[voice] captured {duration_ms}ms of speech from user {user_id} "
                  f"(queue: {segment_queue.qsize()})")
            segment_queue.put_nowait({"user_id": user_id, "pcm": pcm, "duration_ms": duration_ms})


def _pcm_to_wav(pcm: bytes) -> io.BytesIO:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    out.seek(0)
    return out


def _transcribe_sync(wav: io.BytesIO) -> str:
    segments, _info = whisper_model.transcribe(
        wav, language="en", beam_size=2,
        initial_prompt=config.WHISPER_PROMPT,
        vad_filter=True, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segments).strip()


# ---------- The strict FIFO pipeline (one segment at a time, in order) ----------

async def stt_worker():
    loop = asyncio.get_running_loop()
    while True:
        seg = await segment_queue.get()
        try:
            t0 = time.monotonic()
            text = await loop.run_in_executor(None, _transcribe_sync, _pcm_to_wav(seg["pcm"]))
            if not text:
                print(f"[stt] heard nothing usable from {seg['user_id']} ({seg['duration_ms']}ms)")
                continue

            who = str(seg["user_id"])
            guild = bot.get_guild(config.GUILD_ID)
            if guild:
                member = guild.get_member(seg["user_id"])
                if member is None:
                    try:
                        member = await guild.fetch_member(seg["user_id"])
                    except Exception:
                        member = None
                if member:
                    who = member.display_name
            print(f'[stt] {who}: "{text}"')

            cmd = radio_parser.parse(text)
            if cmd is None:
                print(f'[stt] ignored (no wake word "{config.WAKE_WORD}")')
                continue
            print(f"[cad] parsed: {cmd}")

            result = cad.execute(cmd, seg["user_id"])
            latency = time.monotonic() - t0
            await post_embed(
                "CAD Update" if result["ok"] else "Not Understood",
                f"{result['summary']}\n\n> 🎙️ **{who}**: \"{text}\" "
                f"*(queue: {segment_queue.qsize()}, {latency:.1f}s)*",
                0x38A169 if result["ok"] else 0xDD6B20)
            if result["ack"]:
                tts_queue.put_nowait(result["ack"])
        except Exception as e:
            print(f"[stt] job failed: {e!r}")
        finally:
            segment_queue.task_done()


# ---------- Piper TTS playback (serialized so replies never overlap) ----------

def _piper_synth_sync(text: str, out_path: str):
    subprocess.run([config.PIPER_BIN, "--model", config.PIPER_MODEL, "--output_file", out_path],
                   input=text.encode(), capture_output=True, timeout=30, check=True)


async def tts_worker():
    loop = asyncio.get_running_loop()
    while True:
        text = await tts_queue.get()
        if not TTS_ENABLED:
            continue
        path = os.path.join(tempfile.gettempdir(), f"cad-tts-{time.monotonic_ns()}.wav")
        try:
            await loop.run_in_executor(None, _piper_synth_sync, text, path)
            vc = voice_client
            if vc and vc.is_connected():
                vc.play(discord.FFmpegPCMAudio(path))
                while vc.is_playing():
                    await asyncio.sleep(0.1)
        except Exception as e:
            print(f"[tts] failed: {e!r}")
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
            tts_queue.task_done()


# ---------- Voice connection: always in the channel ----------

async def _recording_finished(sink, *args):
    pass


async def voice_keeper():
    """Joins the dispatch voice channel and rejoins forever if disconnected."""
    global voice_client, current_sink
    while True:
        try:
            if voice_client and voice_client.is_connected():
                await asyncio.sleep(5)
                continue
            channel = bot.get_channel(config.VOICE_CHANNEL_ID) or \
                await bot.fetch_channel(config.VOICE_CHANNEL_ID)
            voice_client = await channel.connect()
            current_sink = StreamSink()
            voice_client.start_recording(current_sink, _recording_finished)
            print(f"[voice] connected and listening in #{channel.name} "
                  f"(TTS {'on' if TTS_ENABLED else 'off'})")
        except Exception as e:
            print(f"[voice] join failed, retrying in 15s: {e!r}")
            await asyncio.sleep(15)


async def post_embed(title: str, description: str, color: int = 0x2B6CB0):
    if dispatch_channel is None:
        return
    try:
        e = discord.Embed(title=title, description=description, colour=color)
        await dispatch_channel.send(embed=e)
    except Exception as e:
        print(f"[post] {e!r}")


async def on_erlc_event(ev: dict):
    if ev["type"] == "join":
        await post_embed("Player Joined", f"**{ev['name']}** joined the in-game server.", 0x38A169)
    elif ev["type"] == "leave":
        await post_embed("Player Left", f"**{ev['name']}** left the in-game server.", 0x718096)
    elif ev["type"] == "auto_offduty":
        await post_embed("Auto Status",
                         f"**{ev['callsign']}** set **10-7** (player {ev['name']} left game).",
                         0xDD6B20)
        tts_queue.put_nowait(f"{ev['callsign'].replace('-', ' ')} shown 10 7, left the game.")


@bot.event
async def on_ready():
    global dispatch_channel, whisper_model, _started
    print(f"Logged in as {bot.user}")
    if _started:
        return
    _started = True

    try:
        dispatch_channel = bot.get_channel(config.DISPATCH_CHANNEL_ID) or \
            await bot.fetch_channel(config.DISPATCH_CHANNEL_ID)
    except Exception:
        print("Could not fetch dispatch channel — check DISPATCH_CHANNEL_ID")

    print(f"[stt] loading whisper model {config.WHISPER_MODEL} (first run downloads it)...")
    from faster_whisper import WhisperModel
    loop = asyncio.get_running_loop()
    whisper_model = await loop.run_in_executor(
        None, lambda: WhisperModel(config.WHISPER_MODEL, device="cpu",
                                   compute_type="int8", cpu_threads=config.WHISPER_THREADS))
    print("[stt] whisper model ready")

    asyncio.create_task(voice_keeper())
    asyncio.create_task(flusher())
    asyncio.create_task(stt_worker())
    asyncio.create_task(tts_worker())
    asyncio.create_task(erlc.sync_loop(on_erlc_event))


bot.run(config.DISCORD_TOKEN)
