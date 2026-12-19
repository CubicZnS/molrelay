"""No redirects, proxy inheritance or plaintext traffic outside loopback."""

import http.client
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

from .contracts import Result


class Rejected(Exception):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"Controller rejected request (HTTP {status})")


class Client:
    def __init__(self, url: str, secret: str):
        target = urlsplit(url)
        if (
            target.path not in ("", "/")
            or target.query
            or target.fragment
            or target.username is not None
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", target.hostname or "")
            or not (
                target.scheme == "https"
                or (target.scheme == "http" and target.hostname == "127.0.0.1")
            )
        ):
            raise ValueError("Use a private https:// host or http://127.0.0.1:port")
        self.host = target.hostname or ""
        self.port = target.port
        self.transport = (
            http.client.HTTPSConnection
            if target.scheme == "https"
            else http.client.HTTPConnection
        )
        self.secret = secret

    def request(self, path: str, body: BaseModel | None = None):
        connection = self.transport(self.host, self.port, timeout=8)
        try:
            payload = body.model_dump_json().encode() if body else None
            connection.request(
                "POST" if body else "GET",
                path,
                payload,
                {"Authorization": "Bearer " + self.secret, "Content-Type": "application/json"},
            )
            response = connection.getresponse()
            if response.status >= 500:
                raise OSError("Controller temporarily unavailable")
            if response.status != 200:
                raise Rejected(response.status)
            raw = response.read(2000001)
            if len(raw) > 2000000:
                raise ValueError("Oversized response")
            return json.loads(raw)
        except (http.client.HTTPException, json.JSONDecodeError) as exc:
            raise OSError("Incomplete controller response") from exc
        finally:
            connection.close()


def export(result: Result, dest: Path):
    if result.error:
        raise ValueError("Calculation failed: " + result.error)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest = {}
    for name, blob in result.files.items():
        (dest / name).write_bytes(blob.text.encode())
        manifest[name] = blob.sha256
    (dest / "sha256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
