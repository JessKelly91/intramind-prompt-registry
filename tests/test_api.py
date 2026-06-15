"""Prompt Registry API tests."""

from __future__ import annotations

import asyncio
import os

os.environ["PROMPT_REGISTRY_DATABASE_URL"] = "sqlite+aiosqlite:///./.pytest_prompt_registry.db"
os.environ["PROMPT_REGISTRY_ADMIN_API_KEY"] = "admin-key"
os.environ["PROMPT_REGISTRY_SERVICE_API_KEY"] = "service-key"
os.environ["PROMPT_REGISTRY_AUTO_CREATE_SCHEMA"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


def _reset_db() -> None:
    async def reset() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(reset())


def test_seed_and_resolve_code_registry_prompt():
    _reset_db()
    with TestClient(app) as client:
        seed_response = client.post(
            "/api/v1/admin/seed",
            headers={"X-API-Key": "admin-key"},
        )
        assert seed_response.status_code == 200
        assert seed_response.json()["seeded"] >= 3

        resolve_response = client.get(
            "/api/v1/prompts/result_synthesis?label=production",
            headers={"X-API-Key": "service-key"},
        )
        assert resolve_response.status_code == 200
        body = resolve_response.json()
        assert body["id"] == "result_synthesis"
        assert body["version"] == 1
        assert body["label"] == "production"
        assert body["source"] == "code-seed"


def test_create_version_set_label_and_attach_eval():
    _reset_db()
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/prompts/custom_prompt/versions",
            headers={"X-API-Key": "admin-key"},
            json={
                "template": "Answer carefully.",
                "message": "initial custom prompt",
                "created_by": "test",
            },
        )
        assert created.status_code == 201
        assert created.json()["version"] == 1

        label = client.put(
            "/api/v1/prompts/custom_prompt/labels/candidate",
            headers={"X-API-Key": "admin-key"},
            json={"version": 1, "actor": "test"},
        )
        assert label.status_code == 200
        assert label.json()["version"] == 1

        eval_response = client.post(
            "/api/v1/prompts/custom_prompt/versions/1/evals",
            headers={"X-API-Key": "service-key"},
            json={
                "judge_model": "llama3.1:8b",
                "metrics": {"faithfulness": 0.91},
                "passed": True,
                "results_ref": "local://eval.json",
            },
        )
        assert eval_response.status_code == 201

        history = client.get(
            "/api/v1/prompts/custom_prompt/history",
            headers={"X-API-Key": "service-key"},
        )
        assert history.status_code == 200
        body = history.json()
        assert body["labels"]["candidate"] == 1
        assert body["evals"]["1"][0]["metrics"]["faithfulness"] == 0.91


def test_auth_is_required_for_prompt_reads():
    _reset_db()
    with TestClient(app) as client:
        response = client.get("/api/v1/prompts")
        assert response.status_code == 422

        response = client.get("/api/v1/prompts", headers={"X-API-Key": "wrong"})
        assert response.status_code == 401
