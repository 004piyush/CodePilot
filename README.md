# CodePilot AI

CodePilot AI is a local-first web IDE with a **Human-in-the-Loop (HITL)** AI coding assistant, **Docker-isolated code execution**, and **local Ollama LLM inference** (`qwen2.5-coder:1.5b` by default).

## Architecture Overview

```text
React + Vite IDE (frontend/)
   │  REST + JWT Auth (/api/auth/*, /api/workspace/*, /api/chat, /api/chat/approve)
   ▼
FastAPI Backend (backend/server.py)
   ├── Agent Orchestration (backend/agent.py, agent_parsers.py, agent_prompts.py)
   │      ├── Local LLM via OpenAI-compatible Ollama API (http://localhost:11434/v1)
   │      └── SQLite HITL Approval Store (backend/approval_store.py)
   ├── Auth & Users (backend/auth.py → SQLite users.db, Google OAuth + Email/Password JWT)
   └── Sandbox & Workspace Tools (backend/tools.py)
          └── Docker Container (`codepilot-runner` from `codepilot-sandbox`) mounted at `/workspace`
```

### Key Features
- **Human-in-the-Loop (HITL) Security Gate:** Read-only inspection (`list_workspace_files`, `read_workspace_file`) runs immediately, while sensitive tools (`write_workspace_file`, `execute_sandbox_command`) pause, persist to SQLite, render a unified diff preview for file edits, and wait for explicit **Approve / Reject** confirmation.
- **Sandboxed Multi-Language Execution:** Executes Python (`python3`), Java (`javac` + `java` with optional `public class` filename auto-sync), and Node.js (`node`) inside an unprivileged `ubuntu:24.04` Docker container (`sandboxuser`) with execution timeouts and path-traversal guards.
- **Local-Model Accuracy Guards:** Includes intent classification with turn/active-file context, bounded multi-step tool inspection, write-vs-run intent re-routing, deterministic runtime command guards, and leaked-JSON/markdown code sanitization tuned for `qwen2.5-coder:1.5b`.
- **Web IDE & Auth:** Monaco code editor, file explorer (create/rename/delete/auto-save), live terminal output, runtime model/temperature/approval settings modal, and Google OAuth 2.0 + email/password JWT authentication.

---

## Project Structure

```text
├── backend/
│   ├── server.py              # FastAPI routes & Docker container lifespan init
│   ├── agent.py               # Chat orchestration, tool loop, HITL staging & follow-ups
│   ├── agent_prompts.py       # System prompts, classifier prompt & tool schemas
│   ├── agent_parsers.py       # Intent classifier, sanitizers, diff & command guards
│   ├── approval_store.py      # SQLite TTL store for pending HITL approvals
│   ├── auth.py                # Google Sign-In & email/password JWT auth
│   ├── tools.py               # Workspace CRUD & Docker sandbox execution
│   ├── Dockerfile             # Ubuntu 24.04 sandbox image (Python 3, OpenJDK 21, Node.js)
│   ├── docker-compose.yml     # Optional compose config for the sandbox container
│   ├── requirements.txt       # Python dependencies
│   ├── .env.example           # Backend environment template
│   └── tests/                 # Pytest unit & integration tests
├── frontend/
│   ├── src/
│   │   ├── App.jsx            # Main IDE layout, editor/terminal/chat panels
│   │   ├── components/        # AuthPage, CodeEditor, FileExplorer, Terminal, SettingsModal, chat/*
│   │   ├── hooks/             # useAgentChat.js, useSandbox.js
│   │   └── utils/             # authHelpers.js, settingsHelpers.js
│   ├── .env.example           # Frontend environment template
│   └── package.json
└── workspace/                 # Host directory bind-mounted to `/workspace` inside Docker
```

---

## Prerequisites

- **Python** 3.11+
- **Node.js** 18+ and npm
- **Docker Desktop** (running)
- **Ollama** installed and running locally

---

## Local Setup & Run

### 1. Pull the Local LLM & Build the Docker Sandbox
```bash
ollama pull qwen2.5-coder:1.5b
docker build -t codepilot-sandbox ./backend
```

### 2. Configure & Start the Backend
```bash
cd backend
python -m venv .venv

# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` as needed:
- `JWT_SECRET`: Strong random secret (32+ characters) for signing 24-hour session tokens
- `GOOGLE_CLIENT_ID`: Optional Google OAuth 2.0 Web Client ID (email/password signup & login work without Google OAuth)
- `OLLAMA_BASE_URL`: Defaults to `http://localhost:11434/v1`
- `OLLAMA_MODEL`: Defaults to `qwen2.5-coder:1.5b`

Start the API server:
```bash
uvicorn server:app --reload --port 8000
```
On startup, `server.py` automatically starts (or creates) the `codepilot-runner` container mounted to `workspace/`.

### 3. Configure & Start the Frontend
```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Running Tests

```bash
# Backend tests (run from repo root)
backend/.venv/Scripts/python.exe -m pytest backend/tests -v

# Frontend production build check
npm --prefix frontend run build
```

---

## Why This Project Runs Locally First

CodePilot relies directly on the local **Docker daemon** (`docker.from_env()` in `backend/tools.py`) to manage the `codepilot-runner` sandbox container and on **Ollama** (`http://localhost:11434/v1`) for zero-cost local inference. Standard free serverless/PaaS platforms (such as Vercel or Render) do not expose a Docker socket or provide sufficient memory/GPU for local LLM inference.

To adapt this architecture for multi-tenant cloud hosting, `backend/tools.py` can be swapped to an ephemeral remote sandbox API (e.g., E2B) with per-user workspaces, and `OLLAMA_BASE_URL` in `backend/agent.py` can point to a hosted OpenAI-compatible inference endpoint.
