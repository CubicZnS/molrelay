r"""Windows Credential Manager launcher for the MolRelay gaussian-v1 worker.

The Worker passphrase is kept in Windows Credential Manager (generic credential)
rather than in a file.  This is the logon task entry point; it reads the
credential and runs the same durable gaussian-v1 worker as
"python -m molrelay worker --engine gaussian-v1".  It never prints the passphrase.

Credential helper commands (run from the repository root):

  .venv\Scripts\python.exe scripts\windows-worker-login.py store [TARGET]
      Reads one passphrase line from stdin and stores it.
  .venv\Scripts\python.exe scripts\windows-worker-login.py check [TARGET]
      Reports only whether the credential exists and its length.
  .venv\Scripts\python.exe scripts\windows-worker-login.py delete [TARGET]
  .venv\Scripts\pythonw.exe scripts\windows-worker-login.py run URL --name win01

With pythonw.exe (no console), stdout/stderr are redirected to
%LOCALAPPDATA%\MolRelay\<slot>-login.log.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
from pathlib import Path

DEFAULT_TARGET = "MolRelay/win01-worker"
DEFAULT_NAME = "win01"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class CredentialError(RuntimeError):
    pass


if sys.platform == "win32":
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class _CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIAL)),
    ]
    _advapi32.CredReadW.restype = wintypes.BOOL
    _advapi32.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD]
    _advapi32.CredWriteW.restype = wintypes.BOOL
    _advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi32.CredDeleteW.restype = wintypes.BOOL
    _advapi32.CredFree.argtypes = [ctypes.c_void_p]
    _advapi32.CredFree.restype = None


def _last_error(context: str) -> CredentialError:
    code = ctypes.get_last_error()
    return CredentialError(f"{context}: {ctypes.FormatError(code).strip()} ({code})")


def read_credential(target: str = DEFAULT_TARGET) -> str:
    """Read the Worker passphrase from Windows Credential Manager."""
    if sys.platform != "win32":
        raise CredentialError("Windows Credential Manager is available on Windows only")
    pointer = ctypes.POINTER(_CREDENTIAL)()
    if not _advapi32.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)):
        raise _last_error(f"No Windows credential for {target!r}")
    try:
        credential = pointer.contents
        blob = ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
    finally:
        _advapi32.CredFree(pointer)
    try:
        value = blob.decode("utf-16-le")
    except UnicodeDecodeError as exc:
        raise CredentialError("Credential blob is not UTF-16") from exc
    if (
        len(value) < 24
        or not value.isascii()
        or not value.isprintable()
        or value != value.strip()
    ):
        raise CredentialError("Stored credential is not a valid Worker passphrase")
    return value


def store_credential(value: str, target: str = DEFAULT_TARGET) -> None:
    """Store the Worker passphrase in Windows Credential Manager (current user)."""
    if sys.platform != "win32":
        raise CredentialError("Windows Credential Manager is available on Windows only")
    blob = value.encode("utf-16-le")
    buffer = ctypes.create_string_buffer(blob, len(blob))
    credential = _CREDENTIAL()
    credential.Flags = 0
    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = target
    credential.Comment = "MolRelay gaussian-v1 worker passphrase"
    credential.CredentialBlobSize = len(blob)
    credential.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE
    credential.UserName = DEFAULT_NAME
    if not _advapi32.CredWriteW(ctypes.byref(credential), 0):
        raise _last_error(f"Cannot store Windows credential for {target!r}")


def delete_credential(target: str = DEFAULT_TARGET) -> bool:
    """Remove the credential.  Returns False when it was already absent."""
    if sys.platform != "win32":
        raise CredentialError("Windows Credential Manager is available on Windows only")
    if _advapi32.CredDeleteW(target, CRED_TYPE_GENERIC, 0):
        return True
    if ctypes.get_last_error() == ERROR_NOT_FOUND:
        return False
    raise _last_error(f"Cannot delete Windows credential for {target!r}")


def _valid_passphrase(value: str) -> str:
    if (
        len(value) < 24
        or not value.isascii()
        or not value.isprintable()
        or value != value.strip()
    ):
        raise ValueError("Use 24+ random printable ASCII characters without surrounding spaces")
    return value


def _stdin_passphrase() -> str:
    value = sys.stdin.buffer.readline(4096).rstrip(b"\r\n")
    try:
        return _valid_passphrase(value.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SystemExit(f"Invalid Worker passphrase on stdin: {exc}") from exc


def _log_stream(name: str):
    """pythonw.exe has no std streams; write to the login log instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MolRelay"
    base.mkdir(parents=True, exist_ok=True)
    slot = "win02" if name == "win02" else "win01"
    stream = (base / f"{slot}-login.log").open("a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def run(
    url: str,
    name: str,
    target: str,
    once: bool = False,
    data: Path | None = None,
    *,
    dual: bool = False,
) -> None:
    """Read the stored passphrase and start the gaussian-v1 pull worker."""
    _log_stream(name)
    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from molrelay.__main__ import local_store
    from molrelay.client import Client
    from molrelay.gworker import work
    from molrelay.winenv import find_gaussian

    secret = read_credential(target)
    print(
        f"Windows Credential Manager credential loaded (target={target}, len={len(secret)}).",
        flush=True,
    )
    exe, _ = find_gaussian()
    if exe is None:
        raise SystemExit("Gaussian 16W not found; check D:/G16W/g16.exe")
    api = Client(url, secret)
    base = data if data is not None else local_store()
    work(api, base / "worker", name, exe, mode="files", timeout=604800, once=once, dual=dual)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    store = commands.add_parser("store", help="store a Worker passphrase read from stdin")
    store.add_argument("target", nargs="?", default=DEFAULT_TARGET)
    check = commands.add_parser(
        "check", help="check that a credential exists without printing it"
    )
    check.add_argument("target", nargs="?", default=DEFAULT_TARGET)
    delete = commands.add_parser("delete", help="delete the stored credential")
    delete.add_argument("target", nargs="?", default=DEFAULT_TARGET)
    run_parser = commands.add_parser("run", help="read the credential and run the worker")
    run_parser.add_argument("url")
    run_parser.add_argument("--name", default=DEFAULT_NAME)
    run_parser.add_argument("--target", default=DEFAULT_TARGET)
    run_parser.add_argument("--once", action="store_true")
    run_parser.add_argument("--dual", action="store_true", help="Guard this slot only")
    run_parser.add_argument(
        "--data", type=Path, help="local store directory (worker/ is appended)"
    )
    args = parser.parse_args(argv)

    if args.command == "store":
        value = _stdin_passphrase()
        store_credential(value, args.target)
        print(f"Stored Windows credential for {args.target!r} ({len(value)} chars).")
        return 0
    if args.command == "check":
        value = read_credential(args.target)
        print(f"Windows credential present for {args.target!r} ({len(value)} chars).")
        return 0
    if args.command == "delete":
        print("deleted" if delete_credential(args.target) else "already absent")
        return 0
    if args.name == "win02" and not args.dual:
        run_parser.error("win02 requires --dual")
    if args.dual and args.name not in ("win01", "win02"):
        run_parser.error("--dual requires win01 or win02")
    run(args.url, args.name, args.target, args.once, args.data, dual=args.dual)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CredentialError as exc:
        print(f"Credential error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
