"""Polls the ER:LC private-server API (v2) and syncs in-game presence with CAD.

Docs: https://apidocs.erlc.gg — requires the ERLC API server pack; key from
in-game Settings -> API key. Sent as the lowercase `server-key` header.
"""
import asyncio

import aiohttp

import config
import db

BASE = "https://api.erlc.gg/v2"


async def sync_loop(on_event):
    """on_event(dict) is called with {"type": "join"|"leave"|"auto_offduty", ...}"""
    if not config.ERLC_SERVER_KEY:
        print("[erlc] no ERLC_SERVER_KEY set, sync disabled")
        return

    prev = None
    delay = config.ERLC_POLL_SECONDS
    headers = {"server-key": config.ERLC_SERVER_KEY}

    async with aiohttp.ClientSession(headers=headers) as session:
        while True:
            try:
                async with session.get(f"{BASE}/server?Players=true",
                                       timeout=aiohttp.ClientTimeout(total=15)) as res:
                    if res.status == 429:
                        retry = int(res.headers.get("retry-after", "30"))
                        delay = max(delay, retry)
                        raise RuntimeError("rate limited")
                    if res.status != 200:
                        detail = ""
                        try:
                            body = await res.json()
                            detail = f" (code {body.get('code', '?')}: {body.get('message') or body.get('error') or ''})"
                        except Exception:
                            pass
                        raise RuntimeError(f"ERLC API -> {res.status}{detail}")
                    data = await res.json()

                players = data.get("Players") or []
                current = {str(p["Player"]).split(":")[0] for p in players}

                if prev is not None:
                    for name in current - prev:
                        await on_event({"type": "join", "name": name})
                    for name in prev - current:
                        await on_event({"type": "leave", "name": name})
                        unit = db.get_unit_by_roblox(name)
                        if unit and unit["status"] != "10-7":
                            db.upsert_unit(unit["callsign"], status="10-7")
                            await on_event({"type": "auto_offduty", "name": name,
                                            "callsign": unit["callsign"]})
                prev = current
                delay = config.ERLC_POLL_SECONDS
            except Exception as e:
                print(f"[erlc] poll failed: {e}")
                delay = min(delay * 2, 300)
            await asyncio.sleep(delay)
