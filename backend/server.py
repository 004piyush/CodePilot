# backend/server.py
import json
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agent import (
    MODEL_NAME,
    check_ollama_health,
    handle_user_chat,
    list_ollama_models,
    resolve_tool_approval,
    stream_user_chat,
)
from auth import get_current_user, router as auth_router
from tools import (
    CONTAINER_NAME,
    WORKSPACE_DIR,
    delete_workspace_file,
    ensure_sandbox_container,
    execute_sandbox_command,
    get_sandbox_health,
    list_workspace_files,
    read_workspace_file,
    rename_workspace_file,
    reset_sandbox_container,
    stream_sandbox_command,
    write_workspace_file,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Ensures the Docker sandbox container is active and properly
    mounted to WORKSPACE_DIR on server boot.
    """
    try:
        ensure_sandbox_container(True)
        print(f"CodePilot Docker sandbox '{CONTAINER_NAME}' initialized at {WORKSPACE_DIR}")
    except Exception as e:
        print(f"⚠️ Docker auto-initialization check skipped/failed: {e}")

    yield


app = FastAPI(title="CodePilot API", lifespan=lifespan)
app.include_router(auth_router)

# Enable CORS for React frontend (Vite default: http://localhost:5173)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----------------- Request / Response Models -----------------


class WorkspaceSaveRequest(BaseModel):
    filename: str
    content: str
    auto_sync_java: bool = True


class RenameRequest(BaseModel):
    old_filename: str
    new_filename: str


class ExecuteRequest(BaseModel):
    command: Optional[str] = None
    code: Optional[str] = None
    language: Optional[str] = None
    filename: Optional[str] = None
    file_name: Optional[str] = None
    timeout_seconds: Optional[int] = None
    auto_sync_java: bool = True


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []
    active_file: Optional[str] = None
    model: Optional[str] = None
    temperature: Optional[float] = None
    auto_sync_java: bool = True


class ApprovalRequest(BaseModel):
    approval_id: str
    approved: bool


# ----------------- Helpers -----------------


def _raise_workspace_error(error_msg: str, default_status: int = 500) -> None:
    if "Access denied" in error_msg:
        raise HTTPException(status_code=403, detail=error_msg)
    if "already exists" in error_msg:
        raise HTTPException(status_code=409, detail=error_msg)
    if "does not exist" in error_msg:
        raise HTTPException(status_code=404, detail=error_msg)
    if "non-empty string" in error_msg:
        raise HTTPException(status_code=400, detail=error_msg)
    raise HTTPException(status_code=default_status, detail=error_msg)


def _build_execute_command(req: ExecuteRequest, resolved_filename: Optional[str] = None) -> str:
    target_filename = resolved_filename or req.filename or req.file_name
    if req.command and req.command.strip():
        return req.command.strip()

    lang = (req.language or "").strip().lower()
    file_target = target_filename or ("HelloWorld.java" if lang == "java" else "main.py")

    # Check extension and JavaScript BEFORE Java so "java" never substring-matches "javascript"
    if file_target.endswith(".js") or lang in ("javascript", "js", "node", "nodejs"):
        return f"node {file_target}"
    if file_target.endswith(".java") or lang == "java":
        path = Path(file_target)
        parent = path.parent.as_posix()
        if parent and parent != ".":
            return f"javac {file_target} && java -cp {parent} {path.stem}"
        return f"javac {file_target} && java {path.stem}"
    if file_target.endswith(".py") or lang in ("python", "python3", "py"):
        return f"python3 {file_target}"
    return f"python3 {file_target}"


def _format_sse(event: str, payload: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


# ----------------- Workspace & Sandbox Endpoints -----------------


@app.get("/api/health")
def health_check():
    sandbox = get_sandbox_health()
    ollama_ok = check_ollama_health()
    is_healthy = sandbox["docker_connected"] and sandbox["container_running"]
    return {
        "status": "ok" if is_healthy else "degraded",
        "service": "CodePilot Backend",
        "docker_connected": sandbox["docker_connected"],
        "container_running": sandbox["container_running"],
        "container_name": sandbox["container_name"],
        "ollama_reachable": ollama_ok,
        "model": MODEL_NAME,
    }


@app.get("/api/models", dependencies=[Depends(get_current_user)])
def list_models():
    return list_ollama_models()


@app.post("/api/sandbox/reset", dependencies=[Depends(get_current_user)])
def reset_sandbox():
    result = reset_sandbox_container()
    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])
    return result


@app.get("/api/workspace/files", dependencies=[Depends(get_current_user)])
def list_files(subdir: str = ""):
    result = list_workspace_files(subdir)
    if "error" in result:
        _raise_workspace_error(result["error"], default_status=404)
    return result


@app.post("/api/workspace/save", dependencies=[Depends(get_current_user)])
def save_file(req: WorkspaceSaveRequest):
    result = write_workspace_file(req.filename, req.content, auto_sync_java=req.auto_sync_java)
    if "error" in result:
        _raise_workspace_error(result["error"], default_status=500)
    return result


@app.post("/api/files/rename", dependencies=[Depends(get_current_user)])
def rename_file(req: RenameRequest):
    result = rename_workspace_file(req.old_filename, req.new_filename)
    if "error" in result:
        _raise_workspace_error(result["error"], default_status=400)
    return result


@app.get("/api/workspace/files/{filename:path}", dependencies=[Depends(get_current_user)])
def get_file(filename: str):
    result = read_workspace_file(filename)
    if "error" in result:
        _raise_workspace_error(result["error"], default_status=404)
    return result


@app.delete("/api/workspace/files/{filename:path}", dependencies=[Depends(get_current_user)])
def remove_file(filename: str):
    result = delete_workspace_file(filename)
    if "error" in result:
        _raise_workspace_error(result["error"], default_status=404)
    return result


@app.post("/api/execute", dependencies=[Depends(get_current_user)])
@app.post("/api/sandbox/execute", dependencies=[Depends(get_current_user)])
def direct_execute(req: ExecuteRequest):
    target_filename = req.filename or req.file_name
    if req.code is not None and target_filename:
        save_res = write_workspace_file(
            target_filename, req.code, auto_sync_java=req.auto_sync_java
        )
        if "error" in save_res:
            _raise_workspace_error(save_res["error"], default_status=500)
        target_filename = save_res.get("filename") or target_filename

    cmd = _build_execute_command(req, resolved_filename=target_filename)
    timeout = req.timeout_seconds or 15
    return execute_sandbox_command(cmd, timeout)


@app.post("/api/execute/stream", dependencies=[Depends(get_current_user)])
def stream_execute(req: ExecuteRequest):
    target_filename = req.filename or req.file_name
    if req.code is not None and target_filename:
        save_res = write_workspace_file(
            target_filename, req.code, auto_sync_java=req.auto_sync_java
        )
        if "error" in save_res:
            _raise_workspace_error(save_res["error"], default_status=500)
        target_filename = save_res.get("filename") or target_filename

    cmd = _build_execute_command(req, resolved_filename=target_filename)
    timeout = req.timeout_seconds or 15

    def event_generator():
        for evt in stream_sandbox_command(cmd, timeout_seconds=timeout):
            yield _format_sse(evt["event"], evt)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# ----------------- AI Agent & Approval Endpoints -----------------


@app.post("/api/chat", dependencies=[Depends(get_current_user)])
def chat_route(req: ChatRequest):
    try:
        history_dicts = [{"role": m.role, "content": m.content} for m in req.history]
        return handle_user_chat(
            message=req.message,
            history=history_dicts,
            active_file=req.active_file,
            model_name=req.model,
            temperature=req.temperature,
            auto_sync_java=req.auto_sync_java,
        )
    except Exception as e:
        print("\n--- CHAT ERROR TRACEBACK ---")
        traceback.print_exc()
        print("----------------------------\n")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/stream", dependencies=[Depends(get_current_user)])
def chat_stream_route(req: ChatRequest):
    history_dicts = [{"role": m.role, "content": m.content} for m in req.history]

    def event_generator():
        try:
            for evt in stream_user_chat(
                message=req.message,
                history=history_dicts,
                active_file=req.active_file,
                model_name=req.model,
                temperature=req.temperature,
                auto_sync_java=req.auto_sync_java,
            ):
                yield _format_sse(evt["event"], evt)
        except Exception as e:
            traceback.print_exc()
            yield _format_sse("error", {"event": "error", "message": str(e)})

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/chat/approve", dependencies=[Depends(get_current_user)])
def approve_route(req: ApprovalRequest):
    try:
        return resolve_tool_approval(
            approval_id=req.approval_id,
            approved=req.approved,
        )
    except Exception as e:
        print("\n--- APPROVE ERROR TRACEBACK ---")
        traceback.print_exc()
        print("-------------------------------\n")
        raise HTTPException(status_code=500, detail=str(e))
