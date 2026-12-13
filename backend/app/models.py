"""Request shapes."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from . import config

Scenario = Literal["cpu_saturation", "memory_pressure", "disk_io_heavy", "network_flood", "multi_resource", "cpu_bursts"]
Severity = Literal["low", "medium", "high"]
Method = Literal["random", "bo", "ga"]
Kind = Literal["cpu", "memory", "disk", "network", "bursty", "stress", "normal"]
Mode = Literal["manual", "approve", "auto"]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")        # a misspelled field is an error, not silently ignored


class OptimiseRequest(Request):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {"scenario": "cpu_saturation", "severity": "high", "method": "bo"}})
    scenario: Scenario
    severity: Severity
    method: Method = "bo"
    budget: int = Field(100, ge=5, le=config.MAX_BUDGET)
    seed: int = Field(0, ge=0, le=2 ** 31 - 1)


class Settings(Request):
    cpu_cap: float
    mem_cap: float
    io_cap: float
    net_cap: float
    workers: float
    priority: float


class FixRequest(Request):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {"container": "3f2a9c1d4e5b"}})
    container: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    settings: Optional[Settings] = None          # leave out to use the checked recommendation
    scenario: Optional[Scenario] = None          # leave out to measure the container and pick
    severity: Optional[Severity] = None
    incident_id: Optional[str] = None            # link the fix to the incident it answers
    approve_review: bool = False                 # a person accepts settings the safety rules sent to review


class WorkloadRequest(Request):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {"kind": "cpu", "intensity": "high"}})
    kind: Kind
    intensity: Severity = "medium"
    memory_mb: int = Field(600, ge=64, le=32768)        # memory and stress only; at most 80% of the Docker machine


class DockerRequest(Request):
    install: Literal[True]                      # the person agreed to install Docker when it is missing


class RollbackRequest(Request):
    fix_id: Optional[str] = None                 # empty = undo the last fix


class ModeRequest(Request):
    mode: Mode


class IncidentRequest(Request):
    source: Literal["chat", "manual"] = "manual"
    text: Optional[str] = Field(None, max_length=2000)
    scenario: Optional[Scenario] = None
    severity: Optional[Severity] = None


class AskRequest(Request):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, json_schema_extra={"example": {"text": "why is my laptop slow?"}})
    text: str = Field(min_length=1, max_length=500)
