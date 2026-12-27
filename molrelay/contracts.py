"""Protocol v1. All peers validate messages, including messages from the controller."""

import hashlib
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    model_serializer,
    model_validator,
)

from .deck import Quantum

Id = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
WorkerName = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
NAMES = {
    "aspirin": "CC(=O)Oc1ccccc1C(=O)O",
    "ethanol": "CCO",
    "butane": "CCCC",
    "caffeine": "Cn1c(=O)c2c(ncn2C)n(C)c1=O",
}
ALIASES = dict(zip(("阿司匹林", "乙醇", "正丁烷", "咖啡因"), NAMES)) | {k: k for k in NAMES}
ARTIFACTS = {"conformers.sdf", "summary.json", "report.md", "candidate.gjf"}


def uid() -> str:
    return uuid4().hex


Capability = Literal["electronic-v1"]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Job(Strict):
    version: Literal["screen-v1"] = "screen-v1"
    smiles: str = Field(min_length=1, max_length=180, pattern=r"^[A-Za-z0-9@+\-=#()/\\\[\]]+$")
    samples: int = Field(default=64, ge=1, le=128)
    seed: int = Field(default=1729, ge=1, le=2147483647)


def plan(text: str, samples: int = 64) -> Job:
    words = re.sub(r"\s+", "", text.lower()).strip("。！!.")
    match = re.fullmatch(
        r"(?:请)?(?:帮我)?(?:搜索|筛选|算一下|计算一下|计算|找出|找|算)?(阿司匹林|正丁烷|乙醇|咖啡因|aspirin|butane|ethanol|caffeine)(?:分子)?(?:的)?(?:(?:最佳|最低能|低能|稳定)?构象(?:搜索|筛选)?|conformers?)?",
        words,
    )
    if not match:
        raise ValueError("Unsupported request. Try 阿司匹林的最佳构象 or use --smiles.")
    return Job(smiles=NAMES[ALIASES[match[1]]], samples=samples)


Task = Job | Quantum
task_model = TypeAdapter(Task)


class Submission(Strict):
    id: Id = Field(default_factory=uid)
    job: Task


class Recovery(Strict):
    """Operator recovery: fail an unfinished job and queue the same work again."""

    label: str = Field(default="", max_length=120)


class RecoveryAll(Strict):
    """One-click outage recovery: optional display labels per batch."""

    labels: dict[Id, str] = Field(default_factory=dict)


class Claim(Strict):
    engine: Literal["screen-v1", "gaussian-v1"] = "screen-v1"
    worker: WorkerName
    attempt: Id
    capabilities: list[Capability] = Field(default_factory=list, max_length=4)

    @model_serializer(mode="wrap")
    def omit_empty_capabilities(self, handler):
        # Old workers use an extra=forbid model for Ticket. Omitting the new
        # field when it is empty lets a new controller keep serving them.
        data = handler(self)
        if not self.capabilities:
            data.pop("capabilities", None)
        return data


WINDOWS_SLOTS = ("win01", "win02")
WINDOWS_CLAIM_PATH = "/claim/windows-v1"
BALANCED_CLAIM_PATH = "/claim/windows-v2"


class WindowsClaim(Strict):
    """Live capacity is transient. Keep it out of durable claims and tickets."""

    claim: Claim
    logical_cpu: int = Field(ge=1)
    total_memory_bytes: int = Field(ge=0)
    available_bytes: int = Field(ge=0)
    free_disk_bytes: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_host(self):
        if self.claim.worker not in WINDOWS_SLOTS or self.claim.engine != "gaussian-v1":
            raise ValueError("Expected a Windows Gaussian slot")
        if self.available_bytes > self.total_memory_bytes:
            raise ValueError("Invalid available memory")
        return self


class BalancedClaim(WindowsClaim):
    """Current commit headroom plus the resident peer's known reservation."""

    commit_free_bytes: int = Field(ge=0)
    peer_attempt: Id | None = None
    peer_private_bytes: int = Field(default=0, ge=0)


class Ticket(Claim):
    id: Id
    job: Task


class Artifact(Strict):
    text: str = Field(min_length=1, max_length=800000)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def verify(self):
        if digest(self.text) != self.sha256:
            raise ValueError("Artifact digest mismatch")
        return self


class Result(Strict):
    files: dict[str, Artifact] = Field(default_factory=dict)
    error: (
        Literal["invalid_molecule", "no_minimum", "engine_failed", "timeout", "interrupted"]
        | None
    ) = None

    @model_validator(mode="after")
    def verify(self):
        if set(self.files) not in (
            [set()] if self.error else [ARTIFACTS, {"summary.json", "job.gjf", "report.md"}]
        ):
            raise ValueError("Unexpected artifact list")
        return self


class Delivery(Claim):
    result: Result
