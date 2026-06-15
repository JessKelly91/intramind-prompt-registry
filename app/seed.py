"""Seed the database from the baked-in ai-agent prompt registry."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import AuditLog, Label, Prompt, PromptVersion
from app.schemas import SeedResponse


def _ai_agent_src_path() -> Path:
    configured = Path(get_settings().ai_agent_src_path)
    if configured.is_absolute():
        return configured
    return (Path(__file__).resolve().parents[1] / configured).resolve()


def _load_code_registry():
    src_path = _ai_agent_src_path()
    if str(src_path) not in sys.path:
        sys.path.insert(0, str(src_path))
    from prompts.registry import REGISTRY  # noqa: PLC0415

    return REGISTRY


async def seed_from_code_registry(
    *,
    session: AsyncSession,
    actor: str | None,
) -> SeedResponse:
    """Idempotently upsert prompts from ``ai-agent/src/prompts/registry.py``."""

    registry = _load_code_registry()
    seeded = 0
    created_versions = 0
    production_labels_created = 0

    for prompt_id, code_prompt in registry.items():
        prompt = await session.get(Prompt, prompt_id)
        if prompt is None:
            prompt = Prompt(id=prompt_id, description=f"Seeded prompt: {prompt_id}")
            session.add(prompt)
            await session.flush()

        existing_version = await session.execute(
            select(PromptVersion).where(
                PromptVersion.prompt_id == prompt_id,
                PromptVersion.content_hash == code_prompt.hash,
            )
        )
        version = existing_version.scalar_one_or_none()
        if version is None:
            target_version = code_prompt.version
            version_collision = await session.execute(
                select(PromptVersion).where(
                    PromptVersion.prompt_id == prompt_id,
                    PromptVersion.version == target_version,
                )
            )
            if version_collision.scalar_one_or_none() is not None:
                max_version = await session.scalar(
                    select(func.max(PromptVersion.version)).where(
                        PromptVersion.prompt_id == prompt_id
                    )
                )
                target_version = (max_version or 0) + 1

            version = PromptVersion(
                prompt_id=prompt_id,
                version=target_version,
                template=code_prompt.template,
                content_hash=code_prompt.hash,
                params={},
                message="Seeded from ai-agent code registry",
                source="code-seed",
                created_by=actor,
            )
            session.add(version)
            await session.flush()
            session.add(
                AuditLog(
                    actor=actor,
                    action="seed",
                    prompt_id=prompt_id,
                    version_id=version.id,
                    label=None,
                    details={"content_hash": code_prompt.hash},
                )
            )
            created_versions += 1

        production = await session.get(
            Label,
            {"prompt_id": prompt_id, "name": "production"},
        )
        if production is None:
            session.add(
                Label(
                    prompt_id=prompt_id,
                    name="production",
                    version_id=version.id,
                    updated_by=actor,
                )
            )
            session.add(
                AuditLog(
                    actor=actor,
                    action="set_label",
                    prompt_id=prompt_id,
                    version_id=version.id,
                    label="production",
                    details={"reason": "first seed"},
                )
            )
            production_labels_created += 1

        seeded += 1

    await session.commit()
    return SeedResponse(
        seeded=seeded,
        created_versions=created_versions,
        production_labels_created=production_labels_created,
    )
