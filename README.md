# IntraMind Prompt Registry

FastAPI + Postgres microservice that serves versioned prompts to the AI agent at runtime. It keeps a code fallback in `ai-agent/src/prompts/registry.py`, while labels such as `production` and `candidate` allow promotion or rollback without redeploying the agent.

## Local Run

```bash
cp .env.example .env
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8010
```

For lightweight local demos without Alembic, set `PROMPT_REGISTRY_AUTO_CREATE_SCHEMA=true`.

## Seed From Code Registry

```bash
python -m app.cli --url http://localhost:8010 --admin-key "$PROMPT_REGISTRY_ADMIN_API_KEY" seed
```

`POST /api/v1/admin/seed` imports `ai-agent/src/prompts/registry.py`, upserts by content hash, and creates the `production` label only when a prompt has no production label yet.

## Runtime API

- `GET /health` is unauthenticated and checks the database connection.
- `GET /api/v1/prompts/{id}?label=production` resolves the active prompt for the agent.
- `POST /api/v1/prompts/{id}/versions` creates a new version.
- `PUT /api/v1/prompts/{id}/labels/{label}` promotes or rolls back by moving a label.
- `POST /api/v1/prompts/{id}/versions/{n}/evals` attaches Ragas/Phoenix-backed evaluation metrics.
- `GET /api/v1/audit` and `GET /api/v1/prompts/{id}/history` expose the timeline.

All API routes except `/health` require `X-API-Key`. The service key can read and attach evals; the admin key can create versions, seed, and move labels.

## Eval-Gated Promotion

After running Ragas with the agent pointed at `PROMPT_REGISTRY_LABEL=candidate`, attach metrics to the candidate version, then promote only if the latest eval run passed and metric thresholds clear:

```bash
python -m app.cli \
  --url http://localhost:8010 \
  --admin-key "$PROMPT_REGISTRY_ADMIN_API_KEY" \
  promote \
  --prompt-id result_synthesis \
  --threshold faithfulness=0.7 \
  --threshold answer_relevancy=0.7
```

## Non-Goals

No per-end-tenant prompt isolation, A/B traffic splitting, SSO/RBAC, or Langfuse integration. Prompts are platform-global and the stack remains self-hosted.
