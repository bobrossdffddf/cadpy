"""Executes parsed commands against the CAD database.

Returns dict(ok, summary, ack) — summary for the dispatch embed, ack for TTS readback.
"""
import config
import db


def _say_callsign(cs: str) -> str:
    return cs.replace("-", " ")


def _say_code(code: str) -> str:
    return code.replace("-", " ")


def execute(cmd: dict, speaker_discord_id) -> dict:
    t = cmd["type"]

    if t == "status":
        callsign = cmd["callsign"]
        if not callsign:
            unit = db.get_unit_by_discord(speaker_discord_id)
            if not unit:
                return {"ok": False,
                        "summary": "Status with no callsign and speaker has no linked unit. "
                                   "Say: dispatch, link me as <callsign>.",
                        "ack": "Unit, identify yourself."}
            callsign = unit["callsign"]
        db.upsert_unit(callsign, status=cmd["code"])
        if not db.get_unit(callsign)["discord_id"] and speaker_discord_id:
            db.upsert_unit(callsign, discord_id=str(speaker_discord_id))
        label = config.TEN_CODES.get(cmd["code"], cmd["code"])
        db.log_event("status", f"{callsign} -> {cmd['code']}")
        return {"ok": True,
                "summary": f"**{callsign}** is now **{cmd['code']}** ({label})",
                "ack": f"{_say_callsign(callsign)}, acknowledged, {_say_code(cmd['code'])}."}

    if t == "new_call":
        call_id = db.create_call(cmd["description"], cmd["location"], cmd["priority"])
        db.log_event("call_open", f"#{call_id} {cmd['description']}")
        loc = f" at **{cmd['location']}**" if cmd["location"] else ""
        return {"ok": True,
                "summary": f"Call **#{call_id}** opened (P{cmd['priority']}): {cmd['description']}{loc}",
                "ack": f"Call {call_id} created, priority {cmd['priority']}."}

    if t == "attach":
        if not db.get_call(cmd["call_id"]):
            return {"ok": False, "summary": f"Call #{cmd['call_id']} not found.",
                    "ack": f"Negative, no call {cmd['call_id']}."}
        db.upsert_unit(cmd["callsign"])
        db.attach_unit(cmd["call_id"], cmd["callsign"])
        db.upsert_unit(cmd["callsign"], status="10-97")
        db.log_event("attach", f"{cmd['callsign']} -> #{cmd['call_id']}")
        return {"ok": True,
                "summary": f"**{cmd['callsign']}** attached to call **#{cmd['call_id']}**",
                "ack": f"{_say_callsign(cmd['callsign'])}, attached to call {cmd['call_id']}."}

    if t == "close_call":
        if not db.close_call(cmd["call_id"]):
            return {"ok": False, "summary": f"Call #{cmd['call_id']} not found or already closed.",
                    "ack": f"Negative, call {cmd['call_id']} is not open."}
        db.log_event("call_close", f"#{cmd['call_id']}")
        return {"ok": True, "summary": f"Call **#{cmd['call_id']}** closed.",
                "ack": f"Call {cmd['call_id']} closed."}

    if t == "bolo":
        bolo_id = db.add_bolo(cmd["description"])
        db.log_event("bolo", cmd["description"])
        return {"ok": True, "summary": f"BOLO **#{bolo_id}** issued: {cmd['description']}",
                "ack": f"BOLO {bolo_id} issued."}

    if t == "link":
        db.upsert_unit(cmd["callsign"], discord_id=str(speaker_discord_id))
        db.log_event("link", f"{cmd['callsign']} <- {speaker_discord_id}")
        return {"ok": True, "summary": f"Speaker linked to **{cmd['callsign']}**",
                "ack": f"{_say_callsign(cmd['callsign'])}, you are linked."}

    return {"ok": False, "summary": f"Heard but not understood: `{cmd.get('text', '')}`", "ack": None}
