"""No redirects, proxy inheritance or plaintext traffic outside loopback."""

import http.client
import json
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

from .contracts import Result, digest
from .deck import Quantum, deck
from .qreport import xyz_text

REQUEST_TIMEOUT = 120  # seconds; a private Tailscale relay can make 512 KiB parts slow.


class Rejected(Exception):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"Controller rejected request (HTTP {status})")


class Client:
    def __init__(self, url: str, secret: str, timeout: float = REQUEST_TIMEOUT):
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
        self.timeout = timeout

    def request(self, path: str, body: BaseModel | None = None):
        connection = self.transport(self.host, self.port, timeout=self.timeout)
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


def download_result(
    api: Client,
    id: str,
    path: Path,
    receipt: dict | None = None,
    attempt: str | None = None,
    progress: Callable[[int, int, str], None] | None = None,
):
    result = Result.model_validate(api.request(f"/jobs/{id}/result"))
    export(result, path)
    if "job.gjf" in result.files:
        from .glog import analyze
        from .transfer import fetch_files

        summary = json.loads(result.files["summary.json"].text)
        q = Quantum.model_validate(summary["job"])
        info = api.request(f"/jobs/{id}")
        gjf = deck(q)
        if (
            info["id"] != id
            or info["state"] != "succeeded"
            or Quantum.model_validate(info["job"]) != q
            or result.files["job.gjf"].text != gjf
        ):
            raise ValueError("Result does not match queued job")
        if receipt and (receipt["id"] != id or receipt["deck_sha256"] != digest(gjf)):
            raise ValueError("Preview and execution differ")
        fetch_files(api, id, path, summary["artifacts"], progress)
        log = path / "job.log"
        if (
            log.stat().st_size > 128_000_000
            or gjf.splitlines()[5].encode() not in log.read_bytes()
        ):
            raise ValueError("Log does not match input")
        structure = receipt.get("structure") if receipt else None
        review = analyze(
            log,
            path / "analysis",
            request=q,
            structure=structure,
            worker_status=summary["analysis"]["status"],
        )
        electronic = summary.get("electronic")
        if electronic is not None or q.cubes != "none":
            from .electronic import attach_download

            attach_download(review, q, electronic, path / "analysis")
        execution = summary.get("execution")
        if execution is not None:
            (path / "execution.json").write_text(
                json.dumps(execution, allow_nan=False, indent=2) + "\n",
                encoding="utf-8",
            )
        sections = review.get("sections") or []
        xyz = xyz_text(sections[-1]) if sections else None
        if xyz:
            (path / "optimized.xyz").write_text(xyz, encoding="ascii")
        (path / "request.json").write_text(q.model_dump_json(indent=2), encoding="utf8")
        if receipt:
            (path / "preview.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")
        manifest = {
            "id": id,
            "attempt": attempt,
            "worker": info["worker"],
            "state": info["state"],
            "engine": q.version,
            "template": review["template"],
            "parser": review["parser"],
            "revision": review["revision"],
            "deck_sha256": result.files["job.gjf"].sha256,
            "preview_sha256": receipt["deck_sha256"] if receipt else None,
            "source_sha256": structure["source_sha256"] if structure else None,
            "artifacts": summary["artifacts"],
            "manual_review": [],
        }
        (path / "provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
        return review
    return None
