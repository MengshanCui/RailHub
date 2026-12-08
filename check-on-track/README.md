# Check-on-Track

This directory contains a source export of the collaborative Check-on-Track
prototype from KenWangWww's original repository, with attribution to the
original contributors. It includes the React/Vite application and FastAPI
modules for authentication, document management and chat.

- `frontend-vite/` contains the React/TypeScript client and a link to the RailHub Harness.
- `backend/app/main.py` composes the API. `backend/main.py` retains the legacy entry point.
- `backend/app/modules/route/` contains the account, file and chat routes.
- `backend/app/modules/vectorSaveTest.py` and `vectorPaperSaveTest.py` contain ingestion experiments.

## Running locally

Use the [RailHub quick start](../README.md#quick-start) for the supported
standalone RAG website and the local Harness demo.

To inspect the original UI, run `npm ci` and `npm run dev -- --host 127.0.0.1`
from `frontend-vite/`. The original backend requires its own Python
environment, MongoDB, Redis, and the model and index configuration called
for by the selected routes. Start from `backend/.env.example`, create a
fresh signing secret and use an empty database for local development.
Run the original backend from `backend/` so its `app` imports resolve.
Its original dependency snapshot includes platform-specific CUDA packages.
The original prototype requires environment setup and end-to-end testing
before deployment.

The railway-specific `railChatRouter.py` is a separate experiment. The
original application does not register it by default. Build any local
indexes with approved or synthetic inputs and use matching embedding
models. Private data archives, credentials, keys and Git history remain
in the private workflow.
