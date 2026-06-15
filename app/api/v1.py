"""Version 1 REST API for the Prompt Registry service."""

from __future__ import annotations

import hashlib
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin, require_reader
from app.db import get_session
from app.models import AuditLog, EvalRun, Label, Prompt, PromptVersion
from app.schemas import (
    AuditLogResponse,
    EvalRunCreate,
    EvalRunResponse,
    LabelResponse,
    LabelSetRequest,
    PromptHistoryResponse,
    PromptResolveResponse,
    PromptSummary,
    PromptVersionCreate,
    PromptVersionResponse,
    SeedResponse,
)
from app.seed import seed_from_code_registry

router = APIRouter(prefix="/api/v1")


def _hash_template(template: str) -> str:
    return hashlib.sha256(template.encode("utf-8")).hexdigest()[:12]


async def _get_prompt(session: AsyncSession, prompt_id: str) -> Prompt:
    prompt = await session.get(Prompt, prompt_id)
    if prompt is None:
        raise HTTPException(status_code=404, detail=f"Prompt '{prompt_id}' not found")
    return prompt


async def _get_version(
    session: AsyncSession,
    prompt_id: str,
    version: int,
) -> PromptVersion:
    result = await session.execute(
        select(PromptVersion).where(
            PromptVersion.prompt_id == prompt_id,
            PromptVersion.version == version,
        )
    )
    prompt_version = result.scalar_one_or_none()
    if prompt_version is None:
        raise HTTPException(
            status_code=404,
            detail=f"Version {version} for prompt '{prompt_id}' not found",
        )
    return prompt_version


async def _write_audit(
    session: AsyncSession,
    *,
    actor: str | None,
    action: str,
    prompt_id: str | None = None,
    version_id: int | None = None,
    label: str | None = None,
    details: dict | None = None,
) -> None:
    session.add(
        AuditLog(
            actor=actor,
            action=action,
            prompt_id=prompt_id,
            version_id=version_id,
            label=label,
            details=details or {},
        )
    )


async def _label_versions(
    session: AsyncSession,
    prompt_ids: list[str],
) -> dict[str, dict[str, int]]:
    if not prompt_ids:
        return {}
    result = await session.execute(
        select(Label.prompt_id, Label.name, PromptVersion.version)
        .join(PromptVersion, PromptVersion.id == Label.version_id)
        .where(Label.prompt_id.in_(prompt_ids))
    )
    labels: dict[str, dict[str, int]] = defaultdict(dict)
    for prompt_id, name, version in result.all():
        labels[prompt_id][name] = version
    return labels


@router.get("/prompts", response_model=list[PromptSummary])
async def list_prompts(
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> list[PromptSummary]:
    result = await session.execute(select(Prompt).order_by(Prompt.id))
    prompts = list(result.scalars())
    labels = await _label_versions(session, [prompt.id for prompt in prompts])
    return [
        PromptSummary(
            id=prompt.id,
            description=prompt.description,
            created_at=prompt.created_at,
            labels=labels.get(prompt.id, {}),
        )
        for prompt in prompts
    ]


@router.get("/prompts/{prompt_id}", response_model=PromptResolveResponse)
async def resolve_prompt(
    prompt_id: str,
    label: str = Query("production"),
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> PromptResolveResponse:
    result = await session.execute(
        select(PromptVersion, Label)
        .join(Label, Label.version_id == PromptVersion.id)
        .where(Label.prompt_id == prompt_id, Label.name == label)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail=f"Label '{label}' for prompt '{prompt_id}' not found",
        )
    version, _label = row
    return PromptResolveResponse(
        id=version.prompt_id,
        version=version.version,
        template=version.template,
        hash=version.content_hash,
        label=label,
        params=version.params or {},
        source=version.source,
    )


@router.get(
    "/prompts/{prompt_id}/versions",
    response_model=list[PromptVersionResponse],
)
async def list_versions(
    prompt_id: str,
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> list[PromptVersionResponse]:
    await _get_prompt(session, prompt_id)
    result = await session.execute(
        select(PromptVersion)
        .where(PromptVersion.prompt_id == prompt_id)
        .order_by(PromptVersion.version.desc())
    )
    return list(result.scalars())


@router.get(
    "/prompts/{prompt_id}/versions/{version}",
    response_model=PromptVersionResponse,
)
async def get_version(
    prompt_id: str,
    version: int,
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> PromptVersion:
    return await _get_version(session, prompt_id, version)


@router.post(
    "/prompts/{prompt_id}/versions",
    response_model=PromptVersionResponse,
    status_code=201,
)
async def create_version(
    prompt_id: str,
    payload: PromptVersionCreate,
    actor: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> PromptVersion:
    prompt = await session.get(Prompt, prompt_id)
    if prompt is None:
        prompt = Prompt(id=prompt_id)
        session.add(prompt)
        await session.flush()

    content_hash = _hash_template(payload.template)
    duplicate = await session.execute(
        select(PromptVersion).where(
            PromptVersion.prompt_id == prompt_id,
            PromptVersion.content_hash == content_hash,
        )
    )
    if duplicate.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Prompt content already exists")

    max_version = await session.scalar(
        select(func.max(PromptVersion.version)).where(
            PromptVersion.prompt_id == prompt_id
        )
    )
    prompt_version = PromptVersion(
        prompt_id=prompt_id,
        version=(max_version or 0) + 1,
        template=payload.template,
        content_hash=content_hash,
        params=payload.params,
        message=payload.message,
        source=payload.source,
        created_by=payload.created_by or actor,
    )
    session.add(prompt_version)
    await session.flush()
    await _write_audit(
        session,
        actor=payload.created_by or actor,
        action="create_version",
        prompt_id=prompt_id,
        version_id=prompt_version.id,
        details={"message": payload.message},
    )
    await session.commit()
    await session.refresh(prompt_version)
    return prompt_version


@router.put(
    "/prompts/{prompt_id}/labels/{label}",
    response_model=LabelResponse,
)
async def set_label(
    prompt_id: str,
    label: str,
    payload: LabelSetRequest,
    actor_key: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> LabelResponse:
    prompt_version = await _get_version(session, prompt_id, payload.version)
    actor = payload.actor or actor_key

    existing = await session.get(Label, {"prompt_id": prompt_id, "name": label})
    previous_version: int | None = None
    if existing is None:
        existing = Label(
            prompt_id=prompt_id,
            name=label,
            version_id=prompt_version.id,
            updated_by=actor,
        )
        session.add(existing)
    else:
        previous = await session.get(PromptVersion, existing.version_id)
        previous_version = previous.version if previous else None
        existing.version_id = prompt_version.id
        existing.updated_by = actor

    action = "set_label"
    if label == "production" and previous_version is not None:
        action = "promote" if prompt_version.version > previous_version else "rollback"

    await _write_audit(
        session,
        actor=actor,
        action=action,
        prompt_id=prompt_id,
        version_id=prompt_version.id,
        label=label,
        details={"previous_version": previous_version, "reason": payload.reason},
    )
    await session.commit()
    await session.refresh(existing)
    return LabelResponse(
        prompt_id=existing.prompt_id,
        name=existing.name,
        version=prompt_version.version,
        updated_by=existing.updated_by,
        updated_at=existing.updated_at,
    )


@router.post(
    "/prompts/{prompt_id}/versions/{version}/evals",
    response_model=EvalRunResponse,
    status_code=201,
)
async def attach_eval(
    prompt_id: str,
    version: int,
    payload: EvalRunCreate,
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> EvalRun:
    prompt_version = await _get_version(session, prompt_id, version)
    eval_run = EvalRun(
        version_id=prompt_version.id,
        judge_model=payload.judge_model,
        metrics=payload.metrics,
        passed=payload.passed,
        results_ref=payload.results_ref,
    )
    session.add(eval_run)
    await session.commit()
    await session.refresh(eval_run)
    return eval_run


@router.get("/audit", response_model=list[AuditLogResponse])
async def list_audit(
    limit: int = Query(100, ge=1, le=500),
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> list[AuditLog]:
    result = await session.execute(
        select(AuditLog).order_by(AuditLog.ts.desc()).limit(limit)
    )
    return list(result.scalars())


@router.get("/prompts/{prompt_id}/history", response_model=PromptHistoryResponse)
async def prompt_history(
    prompt_id: str,
    _: str = Depends(require_reader),
    session: AsyncSession = Depends(get_session),
) -> PromptHistoryResponse:
    prompt = await _get_prompt(session, prompt_id)
    labels = (await _label_versions(session, [prompt_id])).get(prompt_id, {})

    version_result = await session.execute(
        select(PromptVersion)
        .where(PromptVersion.prompt_id == prompt_id)
        .order_by(PromptVersion.version.desc())
    )
    versions = list(version_result.scalars())
    version_ids = [version.id for version in versions]

    evals_by_version: dict[int, list[EvalRunResponse]] = {v.version: [] for v in versions}
    if version_ids:
        eval_result = await session.execute(
            select(EvalRun)
            .where(EvalRun.version_id.in_(version_ids))
            .order_by(EvalRun.created_at.desc())
        )
        version_number_by_id = {version.id: version.version for version in versions}
        for eval_run in eval_result.scalars():
            evals_by_version[version_number_by_id[eval_run.version_id]].append(
                EvalRunResponse.model_validate(eval_run)
            )

    audit_result = await session.execute(
        select(AuditLog)
        .where(AuditLog.prompt_id == prompt_id)
        .order_by(AuditLog.ts.desc())
        .limit(100)
    )

    return PromptHistoryResponse(
        prompt=PromptSummary(
            id=prompt.id,
            description=prompt.description,
            created_at=prompt.created_at,
            labels=labels,
        ),
        versions=[PromptVersionResponse.model_validate(v) for v in versions],
        labels=labels,
        evals=evals_by_version,
        audit=[AuditLogResponse.model_validate(a) for a in audit_result.scalars()],
    )


@router.post("/admin/seed", response_model=SeedResponse)
async def seed_registry(
    actor: str = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> SeedResponse:
    return await seed_from_code_registry(session=session, actor=actor)
