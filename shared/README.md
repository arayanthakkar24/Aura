# Shared Typed API Contracts

Single source of truth for request/response types shared between `apps/desktop` (TypeScript) and `services/backend/app` (Python Pydantic).

- `contracts.json` — Language-neutral JSON Schema definitions.
- `api_types.ts` — Exact TypeScript interfaces for the React frontend and IPC wrappers.

Keep changes in `contracts.json`, `api_types.ts`, and `services/backend/app/api/schemas.py` synchronized.
