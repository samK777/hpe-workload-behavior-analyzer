"""Request shapes. Field names are a proposal until the team agrees on them."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import config

Scenario = Literal["cpu_saturation", "memory_pressure", "disk_io_heavy", "network_flood", "multi_resource", "cpu_bursts"]
Severity = Literal["low", "medium", "high"]
Method = Literal["random", "bo", "ga"]


class OptimiseRequest(BaseModel):
    scenario: Scenario
    severity: Severity
    method: Method = "bo"
    budget: int = Field(100, ge=5, le=config.MAX_BUDGET)
    seed: int = 0


class Settings(BaseModel):
    cpu_cap: float
    mem_cap: float
    io_cap: float
    net_cap: float
    workers: float
    priority: float


class FixRequest(BaseModel):
    container: str
    settings: Optional[Settings] = None          # give settings, or scenario+severity to use the recommendation
    scenario: Optional[Scenario] = None
    severity: Optional[Severity] = None
    incident_id: Optional[str] = None            # link the fix to the incident it answers


class WorkloadRequest(BaseModel):
    kind: Literal["cpu", "memory", "disk", "network"]
    memory_mb: int = Field(600, ge=64, le=1500)


class RollbackRequest(BaseModel):
    fix_id: Optional[str] = None                 # empty = undo the last fix


class IncidentRequest(BaseModel):
    source: Literal["chat", "manual"] = "manual"
    text: Optional[str] = None
    scenario: Optional[Scenario] = None
    severity: Optional[Severity] = None
