"""Read-only completion notifications for the local MolRelay queue (Bark)."""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib import error, parse, request

BARK_ORIGIN = "https://api.day.app"
KEYCHAIN_SERVICE = "local.molrelay.bark.v1"
KEYCHAIN_ACCOUNT = "bark"
STATE_VERSION = 1
STATE_FILE = "notify-state.json"
LOG_FILE = "notify.log"
ACTIVE_STATES = ("waiting", "queued", "running")
LOGGER = logging.getLogger("molrelay.notify")


class BarkError(RuntimeError):
    """The Bark endpoint rejected or did not receive the notification."""


@dataclass(frozen=True)
class Notification:
    """One terminal job or batch outcome to announce."""

    key: str
    state: str
    title: str
    body: str


def scientific_status(result: str | None) -> str | None:
    """Return the saved Gaussian science status without trusting a missing result."""
    if not result:
        return None
    try:
        files = json.loads(result)["files"]
        summary = json.loads(files["summary.json"]["text"])
        status = summary["analysis"]["status"]
    except (KeyError, TypeError, ValueError):
        return None
    return status if isinstance(status, str) else None


def _job_notification(id: str, state: str, status: str | None) -> Notification:
    short = id[:8]
    key = "job:" + id
    if state == "succeeded":
        if status == "normal":
            return Notification(
                key, state, "MolRelay · 计算完成", f"任务 {short} 已回传并通过科学检查。"
            )
        if status == "review":
            return Notification(
                key,
                state,
                "MolRelay · 已回传，待复核",
                f"任务 {short} 已回传，科学检查需复核。",
            )
        return Notification(key, state, "MolRelay · 任务已回传", f"任务 {short} 已回传。")
    if state == "failed":
        return Notification(
            key, state, "MolRelay · 计算失败", f"任务 {short} 失败，请打开面板查看。"
        )
    if state == "cancelled":
        return Notification(key, state, "MolRelay · 任务已取消", f"任务 {short} 已取消。")
    if state == "blocked":
        return Notification(
            key, state, "MolRelay · 任务受阻", f"任务 {short} 因前置步骤未被放行。"
        )
    return Notification(key, state, "MolRelay · 任务已结束", f"任务 {short} 状态：{state}。")


def _batch_notification(id: str, state: str, steps: list[sqlite3.Row]) -> Notification:
    key = "batch:" + id
    short = id[:8]
    if state == "complete":
        return Notification(
            key,
            state,
            "MolRelay · 批次完成",
            f"批次 {short} 共 {len(steps)} 步，已全部通过科学检查。",
        )
    if state == "cancelled":
        return Notification(
            key, state, "MolRelay · 批次已取消", f"批次 {short} 已取消（共 {len(steps)} 步）。"
        )
    counts: Counter[str] = Counter()
    for step in steps:
        if step["state"] == "succeeded":
            label = "normal" if scientific_status(step["result"]) == "normal" else "review"
        else:
            label = step["state"]
        counts[label] += 1
    labels = {
        "normal": "通过",
        "review": "待复核",
        "failed": "失败",
        "cancelled": "取消",
        "blocked": "受阻",
    }
    parts = [
        f"{labels[word]} {counts[word]}"
        for word in ("normal", "review", "failed", "cancelled", "blocked")
        if counts[word]
    ]
    for word in sorted(set(counts) - set(labels)):
        parts.append(f"{word} {counts[word]}")
    summary = "，".join(parts) or "没有步骤"
    return Notification(
        key, state, "MolRelay · 批次已结束", f"批次 {short} 共 {len(steps)} 步：{summary}。"
    )


def terminal_notifications(database: Path) -> list[Notification]:
    """Read terminal outcomes; batch steps only contribute to their batch."""
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        notes = [
            _job_notification(row["id"], row["state"], scientific_status(row["result"]))
            for row in db.execute(
                "SELECT id,state,result FROM jobs "
                "WHERE (batch IS NULL OR batch='') AND state NOT IN (?,?,?) "
                "ORDER BY updated, rowid",
                ACTIVE_STATES,
            )
        ]
        for batch in db.execute("SELECT id,cancelled FROM batches ORDER BY rowid").fetchall():
            steps = db.execute(
                "SELECT state,result FROM jobs WHERE batch=? ORDER BY rowid",
                (batch["id"],),
            ).fetchall()
            if not steps:
                continue
            if not batch["cancelled"] and any(s["state"] in ACTIVE_STATES for s in steps):
                continue
            if batch["cancelled"]:
                state = "cancelled"
            elif all(
                step["state"] == "succeeded" and scientific_status(step["result"]) == "normal"
                for step in steps
            ):
                state = "complete"
            else:
                state = "incomplete"
            notes.append(_batch_notification(batch["id"], state, steps))
    return notes


def load_seen(path: Path) -> dict[str, str] | None:
    """Load announced terminal states, or None before the first baseline."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    seen = document.get("seen") if isinstance(document, dict) else None
    if (
        not isinstance(document, dict)
        or document.get("version") != STATE_VERSION
        or not isinstance(seen, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in seen.items())
    ):
        raise ValueError("Invalid notification state file")
    return dict(seen)


def save_seen(path: Path, seen: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"version": STATE_VERSION, "seen": dict(sorted(seen.items()))}
    data = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def watch_once(
    database: Path, state_path: Path, deliver: Callable[[Notification], None]
) -> dict[str, object]:
    """Seed on first run, then deliver each new terminal outcome once."""
    notes = terminal_notifications(database)
    seen = load_seen(state_path)
    if seen is None:
        save_seen(state_path, {note.key: note.state for note in notes})
        LOGGER.info("baseline: %d existing terminal outcomes", len(notes))
        return {"baseline": len(notes), "sent": [], "failed": []}
    sent: list[str] = []
    failed: list[str] = []
    for note in notes:
        if seen.get(note.key) == note.state:
            continue
        try:
            deliver(note)
        except BarkError as exc:
            LOGGER.warning("Bark delivery failed for %s: %s", note.key, type(exc).__name__)
            failed.append(note.key)
            continue
        seen[note.key] = note.state
        save_seen(state_path, seen)
        sent.append(note.key)
        LOGGER.info("sent %s %s", note.key, note.state)
    return {"baseline": None, "sent": sent, "failed": failed}


def parse_bark_key(text: str) -> str:
    value = text.strip()
    if not value:
        raise ValueError("Bark device key is empty")
    if "://" in value:
        url = parse.urlsplit(value)
        if url.scheme not in ("http", "https") or url.hostname != "api.day.app":
            raise ValueError("Use the Bark api.day.app test URL or the device key")
        value = parse.unquote(url.path.lstrip("/").split("/", 1)[0])
    if not value or any(char.isspace() for char in value) or "/" in value:
        raise ValueError("That is not a Bark device key")
    return value


def load_bark_key() -> str:
    if sys.platform != "darwin":
        raise RuntimeError("Bark Keychain access is macOS-only")
    try:
        done = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("macOS Keychain is unavailable") from None
    key = done.stdout.strip()
    if done.returncode or not key:
        raise RuntimeError(
            "Cannot read the Bark key from the login Keychain. Run in the logged-in "
            "Mac Terminal (not SSH); run notify set-key if the item is missing."
        )
    return key


def store_bark_key(key: str) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("Bark Keychain access is macOS-only")
    try:
        done = subprocess.run(
            [
                "/usr/bin/security",
                "add-generic-password",
                "-U",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
                key,
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("macOS Keychain is unavailable") from None
    if done.returncode:
        raise RuntimeError("Could not store the Bark key in the login Keychain")


def send_bark(device_key: str, note: Notification, timeout: float = 15.0) -> None:
    payload = {
        "device_key": device_key,
        "title": note.title,
        "body": note.body,
        "group": "MolRelay",
        "level": "timeSensitive",
        "id": "molrelay-" + note.key.replace(":", "-"),
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    http_request = request.Request(
        BARK_ORIGIN + "/push",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with request.urlopen(http_request, timeout=timeout) as response:
            status = response.status
            raw = response.read(65536)
    except error.HTTPError as exc:
        raise BarkError(f"Bark HTTP {exc.code}") from None
    except error.URLError as exc:
        raise BarkError(f"Bark connection {type(exc.reason).__name__}") from None
    except OSError as exc:
        raise BarkError(f"Bark connection {type(exc).__name__}") from None
    if status != 200:
        raise BarkError(f"Bark HTTP {status}")
    try:
        reply = json.loads(raw)
    except ValueError:
        raise BarkError("Bark returned invalid JSON") from None
    if not isinstance(reply, dict) or str(reply.get("code")) != "200":
        raise BarkError("Bark rejected the notification")


def default_data() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MolRelay"
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "MolRelay"
    return Path.home() / ".local" / "share" / "molrelay"


def _configure_logging(path: Path) -> None:
    handler = RotatingFileHandler(path, maxBytes=524_288, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOGGER.setLevel(logging.INFO)
    LOGGER.handlers.clear()
    LOGGER.addHandler(handler)
    LOGGER.propagate = False


def _watch(data: Path, interval: float, once: bool) -> int:
    if sys.platform != "darwin":
        raise RuntimeError("Bark Keychain access is macOS-only")

    import fcntl

    os.umask(0o077)
    data.mkdir(parents=True, exist_ok=True)
    lock = (data / "notify.lock").open("a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError("A MolRelay notification watcher is already running") from None
    _configure_logging(data / LOG_FILE)
    try:
        device_key = load_bark_key()
    except RuntimeError:
        LOGGER.exception("Bark key unavailable")
        raise
    LOGGER.info("watcher started: interval=%ss", interval)
    database = data / "queue.sqlite"
    state_path = data / STATE_FILE

    def deliver(note: Notification) -> None:
        send_bark(device_key, note)

    while True:
        try:
            summary = watch_once(database, state_path, deliver)
        except Exception as exc:
            LOGGER.exception("notification cycle failed: %s", type(exc).__name__)
            if once:
                raise
        else:
            if once:
                print(json.dumps(summary, ensure_ascii=False, sort_keys=True), flush=True)
                return 0
        time.sleep(interval)


def _set_key() -> None:
    if not sys.stdin.isatty():
        raise RuntimeError("Run notify set-key in an interactive terminal")
    raw = getpass.getpass("Bark device key or test URL (hidden): ")
    store_bark_key(parse_bark_key(raw))
    print(json.dumps({"stored": True, "service": KEYCHAIN_SERVICE}))


def _test() -> None:
    note = Notification(
        "test:bark", "test", "MolRelay · Bark 测试", "Mac mini → Bark 的完成通知链路已接通。"
    )
    send_bark(load_bark_key(), note)
    print(json.dumps({"sent": True}))


def cli(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="molrelay notify")
    commands = parser.add_subparsers(dest="cmd", required=True)
    watch = commands.add_parser(
        "watch", help="watch the local queue and send Bark notifications"
    )
    watch.add_argument("--data", type=Path, default=default_data())
    watch.add_argument("--interval", type=float, default=30.0)
    watch.add_argument("--once", action="store_true")
    commands.add_parser("set-key", help="store a Bark device key in the login Keychain")
    commands.add_parser("test", help="send a test notification through Bark")
    args = parser.parse_args(argv)
    if args.cmd == "watch":
        if args.interval < 1:
            raise ValueError("Choose an interval of at least 1 second")
        _watch(args.data, args.interval, args.once)
    elif args.cmd == "set-key":
        _set_key()
    else:
        _test()
