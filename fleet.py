"""Per-bot status for the desk board.

Bots post one line at a time. This module keeps each bot's latest line,
classifies it, and derives the Grokky face. Nothing here creates tiles.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from deskboard_config import ROOT

WIDGETS_PATH = Path(os.environ["DESKBOARD_WIDGETS"]) if os.environ.get("DESKBOARD_WIDGETS") else ROOT / "widgets.json"
PATH = Path(os.environ["DESKBOARD_FLEET"]) if os.environ.get("DESKBOARD_FLEET") else WIDGETS_PATH.with_name("fleet.json")
LOCK = PATH.with_name(PATH.name + ".lock")

STATES = ("needs_you", "error", "working", "done", "idle")
FACES = (
    "idle",
    "waiting_on_you",
    "working",
    "done",
    "error",
    "thinking",
    "sleeping",
)
FACE_ALIASES = {
    "waiting": "waiting_on_you",
    "needs_you": "waiting_on_you",
    "needs-you": "waiting_on_you",
    "attention": "waiting_on_you",
    "sleep": "sleeping",
    "happy": "done",
}
SOURCE_MAX = 24
TEXT_MAX = 80
LINE_MAX = 80
STALE_SEC = 86400
DONE_FACE_SEC = 900
BOT_CAP = 24

# Same order as Grokky's relay: first match wins.
_RULES = (
    (
        "needs_you",
        re.compile(
            r"needs you|needs a look|please review|awaiting your reply|your ok|approve|"
            r"ready for review|blocked|waiting on you|needs approval",
            re.I,
        ),
    ),
    (
        "error",
        re.compile(
            r"failed|error|declined|offline|timed out|rejected|aborted|unreachable|not responding",
            re.I,
        ),
    ),
    ("idle", re.compile(r"nothing new|no changes|in sync|all clear|no card moves", re.I)),
    (
        "working",
        re.compile(
            r"starting|running|drafting|in progress|underway|processing|building|deploying|generating",
            re.I,
        ),
    ),
)

_lock = threading.Lock()


class FleetError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def classify(text: str, state: str | None = None) -> str:
    if state:
        cleaned = str(state).strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "needsyou": "needs_you",
            "waiting": "needs_you",
            "waiting_on_you": "needs_you",
            "fail": "error",
            "failed": "error",
            "busy": "working",
            "quiet": "idle",
        }
        cleaned = aliases.get(cleaned, cleaned)
        if cleaned not in STATES:
            raise FleetError("state must be needs_you, error, working, done, or idle")
        return cleaned
    line = " ".join(str(text or "").split())
    for name, pattern in _RULES:
        if pattern.search(line):
            return name
    return "done"


def normalize_face(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise FleetError("face must be text")
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    cleaned = FACE_ALIASES.get(cleaned, cleaned)
    if cleaned not in FACES:
        raise FleetError("face must be idle, waiting_on_you, working, done, error, thinking, or sleeping")
    return cleaned


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime | None = None) -> str:
    stamp = moment or _now()
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        text = value.replace("Z", "+00:00")
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def _empty() -> dict:
    return {"bots": {}, "grokky": {"face": None, "line": None, "updated_at": None}}


def _read_unlocked() -> dict:
    if not PATH.exists():
        return _empty()
    try:
        raw = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty()
    if not isinstance(raw, dict):
        return _empty()
    bots = raw.get("bots") if isinstance(raw.get("bots"), dict) else {}
    grokky = raw.get("grokky") if isinstance(raw.get("grokky"), dict) else {}
    clean_bots = {}
    for key, item in bots.items():
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or key)[:SOURCE_MAX]
        clean_bots[source] = {
            "source": source,
            "text": str(item.get("text") or "")[:TEXT_MAX],
            "state": item.get("state") if item.get("state") in STATES else "idle",
            "posted_at": item.get("posted_at") if isinstance(item.get("posted_at"), str) else _iso(),
            "acked": bool(item.get("acked")),
        }
    face = grokky.get("face")
    try:
        face = normalize_face(face) if face else None
    except FleetError:
        face = None
    line = grokky.get("line")
    if not isinstance(line, str) or not line.strip():
        line = None
    else:
        line = " ".join(line.split())[:LINE_MAX]
    return {
        "bots": clean_bots,
        "grokky": {
            "face": face,
            "line": line,
            "updated_at": grokky.get("updated_at") if isinstance(grokky.get("updated_at"), str) else None,
        },
    }


def _write_unlocked(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(PATH)


def _transaction(fn):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        LOCK.touch(exist_ok=True)
        with open(LOCK, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                return fn()
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _plain(value, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise FleetError(f"{field} must be text")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise FleetError(f"{field} must be one plain line")
    value = " ".join(value.split())
    if not value:
        raise FleetError(f"{field} must not be empty")
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def record(source: str, text: str, state: str | None = None, now: datetime | None = None) -> dict:
    source = _plain(source, "source", SOURCE_MAX)
    text = _plain(text, "text", TEXT_MAX)
    kind = classify(text, state)
    stamp = _iso(now)

    def run():
        data = _read_unlocked()
        bots = data["bots"]
        if source not in bots and len(bots) >= BOT_CAP:
            oldest = min(bots.values(), key=lambda item: item.get("posted_at") or "")
            bots.pop(oldest["source"], None)
        bots[source] = {
            "source": source,
            "text": text,
            "state": kind,
            "posted_at": stamp,
            "acked": False,
        }
        _write_unlocked(data)
        return snapshot(data, now=now)

    return _transaction(run)


def ack(source: str) -> dict:
    source = _plain(source, "source", SOURCE_MAX)

    def run():
        data = _read_unlocked()
        bot = data["bots"].get(source)
        if bot is None:
            raise FleetError("bot not found", 404)
        bot["acked"] = True
        _write_unlocked(data)
        return snapshot(data)

    return _transaction(run)


def set_grokky(face=None, line=None, clear: bool = False) -> dict:
    def run():
        data = _read_unlocked()
        if clear:
            data["grokky"] = {"face": None, "line": None, "updated_at": _iso()}
        else:
            current = data["grokky"]
            if face is None:
                next_face = current.get("face")
            elif face == "":
                next_face = None
            else:
                next_face = normalize_face(face)
            if line is None:
                next_line = current.get("line")
            elif line == "":
                next_line = None
            else:
                next_line = _plain(line, "line", LINE_MAX)
            data["grokky"] = {"face": next_face, "line": next_line, "updated_at": _iso()}
        _write_unlocked(data)
        return snapshot(data)

    return _transaction(run)


def snapshot(data: dict | None = None, now: datetime | None = None) -> dict:
    payload = data if data is not None else _transaction(_read_unlocked)
    moment = now or _now()
    bots = []
    for item in payload.get("bots", {}).values():
        posted = _parse_iso(item.get("posted_at") or "")
        age = int((moment - posted).total_seconds()) if posted else 0
        bots.append(
            {
                "source": item["source"],
                "text": item["text"],
                "state": item["state"],
                "posted_at": item["posted_at"],
                "acked": bool(item.get("acked")),
                "age_sec": max(0, age),
                "stale": age >= STALE_SEC,
            }
        )
    bots.sort(key=lambda item: (_rank(item), item.get("posted_at") or ""), reverse=False)
    grokky = _derive_grokky(payload, bots, moment)
    waiting = [item for item in bots if item["state"] == "needs_you" and not item["acked"]]
    return {"bots": bots, "waiting": waiting, "grokky": grokky}


def _rank(item: dict) -> tuple:
    order = {"needs_you": 0, "error": 1, "working": 2, "done": 3, "idle": 4}
    acked_wait = 1 if item["state"] == "needs_you" and item.get("acked") else 0
    stale = 1 if item.get("stale") else 0
    return (acked_wait, stale, order.get(item["state"], 9), item["source"].lower())


def _derive_grokky(payload: dict, bots: list[dict], moment: datetime) -> dict:
    override = payload.get("grokky") or {}
    waiting = [item for item in bots if item["state"] == "needs_you" and not item["acked"]]
    errors = [item for item in bots if item["state"] == "error" and not item.get("stale")]
    working = [item for item in bots if item["state"] == "working" and not item.get("stale")]
    recent_done = []
    for item in bots:
        if item["state"] != "done":
            continue
        posted = _parse_iso(item.get("posted_at") or "")
        if posted and (moment - posted).total_seconds() <= DONE_FACE_SEC:
            recent_done.append(item)
    if waiting:
        face, line = "waiting_on_you", _waiting_line(len(waiting))
    elif errors:
        face, line = "error", "Something went wrong"
    elif working:
        face, line = "working", "Bots are working"
    elif recent_done:
        face, line = "done", "A job just finished"
    else:
        face, line = "idle", "All quiet"
    if override.get("face"):
        face = override["face"]
    if override.get("line"):
        line = override["line"]
    return {
        "face": face,
        "line": line,
        "override_face": override.get("face"),
        "override_line": override.get("line"),
        "waiting_count": len(waiting),
    }


def _waiting_line(count: int) -> str:
    if count == 1:
        return "1 thing needs you"
    return f"{count} things need you"


def read() -> dict:
    return snapshot()
