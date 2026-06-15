"""Pydantic request and response models for the Prompt Registry API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PromptSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    description: str | None = None
    created_at: datetime
    labels: dict[str, int] = Field(default_factory=dict)


class PromptResolveResponse(BaseModel):
    id: str
    version: int
    template: str
    hash: str
    label: str
    params: dict[str, Any] = Field(default_factory=dict)
    source: str


class PromptVersionCreate(BaseModel):
    template: str = Field(min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None
    created_by: str | None = None
    source: str = "api"


class PromptVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    prompt_id: str
    version: int
    template: str
    content_hash: str
    params: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None
    source: str
    created_by: str | None = None
    created_at: datetime


class LabelSetRequest(BaseModel):
    version: int
    actor: str | None = None
    reason: str | None = None


class LabelResponse(BaseModel):
    prompt_id: str
    name: str
    version: int
    updated_by: str | None = None
    updated_at: datetime


class EvalRunCreate(BaseModel):
    judge_model: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    passed: bool
    results_ref: str | None = None


class EvalRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version_id: int
    judge_model: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    passed: bool
    results_ref: str | None = None
    created_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: str | None = None
    action: str
    prompt_id: str | None = None
    version_id: int | None = None
    label: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    ts: datetime


class PromptHistoryResponse(BaseModel):
    prompt: PromptSummary
    versions: list[PromptVersionResponse]
    labels: dict[str, int]
    evals: dict[int, list[EvalRunResponse]]
    audit: list[AuditLogResponse]


class SeedResponse(BaseModel):
    seeded: int
    created_versions: int
    production_labels_created: int
