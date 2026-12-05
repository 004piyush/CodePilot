# backend/tools.py
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
import docker

# Workspace mount directory on host
WORKSPACE_DIR = Path(__file__).resolve().parent.parent / "workspace"
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

CONTAINER_NAME = "codepilot-runner"
IMAGE_NAME = "codepilot-sandbox"
CANDIDATE_CONTAINERS = [CONTAINER_NAME, IMAGE_NAME]
DEFAULT_EXEC_TIMEOUT_SECONDS = 15
MAX_EXEC_OUTPUT_CHARS = 16000
IGNORED_WORKSPACE_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    ".pytest_cache",
}

# Tool functions requiring explicit human approval before running
SENSITIVE_TOOLS = {"execute_sandbox_command", "write_workspace_file"}


def _resolve_workspace_path(filename: str) -> Path:
    """Resolves a relative filename safely inside WORKSPACE_DIR."""
    if not filename or not isinstance(filename, str):
        raise ValueError("Filename must be a non-empty string.")

    cleaned = filename.strip().replace("\\", "/").lstrip("/")
    if not cleaned:
        raise ValueError("Filename must be a non-empty string.")

    workspace_root = WORKSPACE_DIR.resolve()
    resolved = (workspace_root / cleaned).resolve()
    if not resolved.is_relative_to(workspace_root):
        raise PermissionError(f"Access denied: '{filename}' escapes workspace directory.")
    return resolved


def list_workspace_files(subdir: str = "") -> Dict[str, Any]:
    """
    List files inside the user's workspace directory (or a safe subdirectory).
    Args:
        subdir: Optional relative subdirectory to list.
    """
    try:
        base_dir = _resolve_workspace_path(subdir) if subdir.strip() else WORKSPACE_DIR.resolve()
    except (ValueError, PermissionError) as e:
        return {"error": str(e)}

    if not base_dir.exists() or not base_dir.is_dir():
        return {"error": f"Directory '{subdir}' does not exist in workspace."}

    workspace_root = WORKSPACE_DIR.resolve()
    files: List[Dict[str, Any]] = []

    for path in sorted(base_dir.rglob("*")):
        if any(part in IGNORED_WORKSPACE_DIRS for part in path.parts):
            continue
        if path.is_file():
            stat = path.stat()
            files.append({
                "filename": path.relative_to(workspace_root).as_posix(),
                "size": stat.st_size,
                "modified_at": stat.st_mtime,
            })

    return {"files": files, "count": len(files)}


def read_workspace_file(
    filename: str,
    start_line: Optional[int] = None,
    end_line: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Read the text contents of a file inside the user's workspace directory.
    Args:
        filename: Name or relative path of the file to inspect.
        start_line: Optional 1-based start line for sliced reads.
        end_line: Optional 1-based end line (inclusive) for sliced reads.
    """
    try:
        file_path = _resolve_workspace_path(filename)
    except (ValueError, PermissionError) as e:
        return {"error": str(e)}

    if not file_path.exists() or not file_path.is_file():
        return {"error": f"File '{filename}' does not exist in workspace."}

    try:
        content = file_path.read_text(encoding="utf-8")
        if start_line is not None or end_line is not None:
            lines = content.splitlines()
            start_idx = max(0, (start_line or 1) - 1)
            end_idx = len(lines) if end_line is None else min(len(lines), end_line)
            sliced = "\n".join(lines[start_idx:end_idx])
            return {
                "filename": filename,
                "content": sliced,
                "start_line": start_idx + 1,
                "end_line": end_idx,
                "total_lines": len(lines),
            }
        return {"filename": filename, "content": content}
    except Exception as e:
        return {"error": f"Failed to read file: {str(e)}"}


JAVA_PUBLIC_CLASS_PATTERN = re.compile(
    r"\bpublic\s+(?:final\s+|abstract\s+)?class\s+([A-Za-z_]\w*)"
)


def extract_java_public_class(content: str) -> Optional[str]:
    """Extracts the public class name from Java source code, if present."""
    if not content:
        return None
    match = JAVA_PUBLIC_CLASS_PATTERN.search(content)
    return match.group(1) if match else None


def rename_workspace_file(old_filename: str, new_filename: str) -> Dict[str, Any]:
    """Safely renames a file inside WORKSPACE_DIR after path-traversal and collision checks."""
    try:
        old_path = _resolve_workspace_path(old_filename)
        new_path = _resolve_workspace_path(new_filename)
    except (ValueError, PermissionError) as e:
        return {"error": str(e)}

    if not old_path.exists() or not old_path.is_file():
        return {"error": f"File '{old_filename}' does not exist in workspace."}

    if old_filename == new_filename:
        return {
            "status": "success",
            "old_filename": old_filename,
            "new_filename": new_filename,
        }

    # Allow case-only renames on case-insensitive filesystems, block overwriting distinct files
    if new_path.exists() and old_path.resolve() != new_path.resolve():
        return {"error": f"Target file '{new_filename}' already exists in workspace."}

    try:
        new_path.parent.mkdir(parents=True, exist_ok=True)
        old_path.rename(new_path)
        return {
            "status": "success",
            "old_filename": old_filename,
            "new_filename": new_filename,
        }
    except Exception as e:
        return {"error": f"Failed to rename file: {str(e)}"}


def write_workspace_file(
    filename: str,
    content: str,
    auto_sync_java: bool = True,
) -> Dict[str, Any]:
    """
    Create or overwrite a file in the workspace directory with the given content.
    Auto-synchronizes `.java` filenames with their `public class` declaration when enabled.
    Args:
        filename: The name of the file to write.
        content: The complete text or code to write to disk.
        auto_sync_java: Whether to rename `.java` files to match their `public class`.
    """
    try:
        file_path = _resolve_workspace_path(filename)
    except (ValueError, PermissionError) as e:
        return {"error": str(e)}

    actual_filename = filename
    actual_path = file_path
    renamed_from: Optional[str] = None

    if auto_sync_java and filename.endswith(".java"):
        class_name = extract_java_public_class(content)
        if class_name:
            parent_dir = Path(filename.replace("\\", "/")).parent.as_posix()
            candidate_filename = (
                f"{class_name}.java"
                if parent_dir in ("", ".")
                else f"{parent_dir}/{class_name}.java"
            )
            if candidate_filename != filename:
                try:
                    candidate_path = _resolve_workspace_path(candidate_filename)
                    collides = candidate_path.exists() and (
                        not file_path.exists() or candidate_path.resolve() != file_path.resolve()
                    )
                    if not collides:
                        if file_path.exists():
                            candidate_path.parent.mkdir(parents=True, exist_ok=True)
                            file_path.rename(candidate_path)
                        actual_filename = candidate_filename
                        actual_path = candidate_path
                        renamed_from = filename
                except (ValueError, PermissionError):
                    pass

    try:
        # Guarantee parent folder existence for nested files
        actual_path.parent.mkdir(parents=True, exist_ok=True)
        actual_path.write_text(content, encoding="utf-8")
        result: Dict[str, Any] = {
            "status": "success",
            "filename": actual_filename,
            "bytes_written": len(content.encode("utf-8")),
        }
        if renamed_from:
            result["renamed_from"] = renamed_from
        return result
    except Exception as e:
        return {"error": f"Failed to write file: {str(e)}"}


def delete_workspace_file(filename: str) -> Dict[str, Any]:
    """Delete a file inside the workspace directory safely."""
    try:
        file_path = _resolve_workspace_path(filename)
    except (ValueError, PermissionError) as e:
        return {"error": str(e)}

    if not file_path.exists() or not file_path.is_file():
        return {"error": f"File '{filename}' does not exist in workspace."}

    try:
        file_path.unlink()
        return {"status": "deleted", "filename": filename}
    except Exception as e:
        return {"error": f"Failed to delete file: {str(e)}"}


def _normalize_mount_source(source: str) -> str:
    """Normalizes Docker Desktop Windows/WSL mount paths for comparison."""
    cleaned = (source or "").strip().replace("\\", "/")
    for prefix in ("/run/desktop/mnt/host/", "/host_mnt/"):
        if cleaned.startswith(prefix) and len(cleaned) > len(prefix):
            rest = cleaned[len(prefix):]
            if len(rest) >= 2 and rest[1] == "/":
                cleaned = f"{rest[0]}:/{rest[2:]}"
            break
    return os.path.normcase(os.path.normpath(cleaned))


def _mount_matches_workspace(container) -> bool:
    """Checks whether the container's /workspace mount points to WORKSPACE_DIR."""
    expected = os.path.normcase(os.path.normpath(str(WORKSPACE_DIR.resolve())))
    try:
        container.reload()
        mounts = container.attrs.get("Mounts", [])
    except Exception:
        return True

    for mount in mounts:
        if mount.get("Destination") == "/workspace":
            actual = _normalize_mount_source(mount.get("Source", ""))
            return actual == expected
    return False


def ensure_sandbox_container(auto_create: bool = True):
    """
    Ensures the Docker sandbox container exists, is mounted to WORKSPACE_DIR, and is running.
    Recreates a stale container if its /workspace bind mount points to an old directory.
    """
    client = docker.from_env()

    for name in CANDIDATE_CONTAINERS:
        try:
            container = client.containers.get(name)
            if not _mount_matches_workspace(container):
                if not auto_create:
                    continue
                container.remove(force=True)
                continue
            if container.status != "running":
                container.start()
                container.reload()
            if container.status == "running":
                return container
        except docker.errors.NotFound:
            continue

    if not auto_create:
        return None

    return client.containers.run(
        IMAGE_NAME,
        command="tail -f /dev/null",
        name=CONTAINER_NAME,
        detach=True,
        volumes={str(WORKSPACE_DIR.resolve()): {"bind": "/workspace", "mode": "rw"}},
        working_dir="/workspace",
    )


def reset_sandbox_container() -> Dict[str, Any]:
    """Stops and removes any existing sandbox container and spins up a fresh one."""
    try:
        client = docker.from_env()
        for name in CANDIDATE_CONTAINERS:
            try:
                container = client.containers.get(name)
                container.remove(force=True)
            except docker.errors.NotFound:
                continue

        fresh = ensure_sandbox_container(auto_create=True)
        if not fresh:
            return {"error": "Failed to recreate sandbox container."}
        return {
            "status": "ok",
            "container_name": getattr(fresh, "name", CONTAINER_NAME),
            "message": "Sandbox container reset and restarted.",
        }
    except Exception as e:
        return {"error": f"Failed to reset sandbox container: {str(e)}"}


def get_sandbox_health() -> Dict[str, Any]:
    """Reports real Docker daemon and sandbox container status without raising."""
    try:
        client = docker.from_env()
        client.ping()
    except Exception as e:
        return {
            "docker_connected": False,
            "container_running": False,
            "container_name": CONTAINER_NAME,
            "error": str(e),
        }

    for name in CANDIDATE_CONTAINERS:
        try:
            container = client.containers.get(name)
            if container.status == "running" and _mount_matches_workspace(container):
                return {
                    "docker_connected": True,
                    "container_running": True,
                    "container_name": name,
                    "error": None,
                }
        except docker.errors.NotFound:
            continue

    return {
        "docker_connected": True,
        "container_running": False,
        "container_name": CONTAINER_NAME,
        "error": f"Container '{CONTAINER_NAME}' is not running.",
    }


def _truncate_output(text: str, limit: int = MAX_EXEC_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n\n... [Output truncated at {limit} characters]"


def _get_running_container():
    """Finds a running sandbox container mounted to WORKSPACE_DIR, or heals/restarts it."""
    client = docker.from_env()
    for name in CANDIDATE_CONTAINERS:
        try:
            c = client.containers.get(name)
            if c.status == "running" and _mount_matches_workspace(c):
                return c
        except docker.errors.NotFound:
            continue

    return ensure_sandbox_container(auto_create=True)


def execute_sandbox_command(
    command: str,
    timeout_seconds: int = DEFAULT_EXEC_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """
    Execute a shell, build, or test command inside the isolated Ubuntu Docker sandbox container.
    Args:
        command: The bash command to execute inside /workspace.
        timeout_seconds: Max runtime before GNU timeout terminates the process.
    """
    if not command or not command.strip():
        return {"exit_code": 1, "output": "", "error": "Command cannot be empty."}

    try:
        container = _get_running_container()
        if not container:
            return {
                "exit_code": 1,
                "output": "",
                "error": "Sandbox container is not running. Ensure 'codepilot-runner' is active.",
            }
    except Exception as e:
        return {
            "exit_code": 1,
            "output": "",
            "error": f"Docker daemon connection error: {str(e)}",
        }

    safe_timeout = max(1, min(int(timeout_seconds), 120))
    try:
        # Use list-form cmd so single quotes inside `command` never break bash parsing,
        # and wrap with GNU `timeout` to stop runaway infinite loops.
        exec_res = container.exec_run(
            cmd=["timeout", "-k", "2", str(safe_timeout), "bash", "-c", command],
            workdir="/workspace",
            demux=True,
        )

        stdout_bytes, stderr_bytes = exec_res.output
        stdout_str = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
        stderr_str = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""

        if exec_res.exit_code == 124:
            timeout_note = f"Command timed out after {safe_timeout}s."
            stderr_str = f"{stderr_str}\n{timeout_note}".strip()

        full_output = stdout_str + (("\n" + stderr_str) if stderr_str else "")
        full_output = _truncate_output(full_output.strip())

        return {
            "exit_code": exec_res.exit_code,
            "output": full_output or "[Process exited with no output]",
            "error": _truncate_output(stderr_str.strip()) if exec_res.exit_code != 0 else None,
        }
    except Exception as e:
        return {
            "exit_code": 1,
            "output": "",
            "error": f"Execution failed: {str(e)}",
        }


def stream_sandbox_command(
    command: str,
    timeout_seconds: int = DEFAULT_EXEC_TIMEOUT_SECONDS,
) -> Iterator[Dict[str, Any]]:
    """Streams stdout/stderr chunks from a Docker sandbox command as events."""
    if not command or not command.strip():
        yield {"event": "error", "message": "Command cannot be empty.", "exit_code": 1}
        return

    try:
        container = _get_running_container()
        if not container:
            yield {
                "event": "error",
                "message": "Sandbox container is not running. Ensure 'codepilot-runner' is active.",
                "exit_code": 1,
            }
            return
    except Exception as e:
        yield {
            "event": "error",
            "message": f"Docker daemon connection error: {str(e)}",
            "exit_code": 1,
        }
        return

    safe_timeout = max(1, min(int(timeout_seconds), 120))
    try:
        api_client = container.client.api
        exec_id = api_client.exec_create(
            container.id,
            cmd=["timeout", "-k", "2", str(safe_timeout), "bash", "-c", command],
            workdir="/workspace",
            stdout=True,
            stderr=True,
        )["Id"]

        for stdout_chunk, stderr_chunk in api_client.exec_start(exec_id, stream=True, demux=True):
            if stdout_chunk:
                yield {
                    "event": "output",
                    "stream": "stdout",
                    "data": stdout_chunk.decode("utf-8", errors="replace"),
                }
            if stderr_chunk:
                yield {
                    "event": "output",
                    "stream": "stderr",
                    "data": stderr_chunk.decode("utf-8", errors="replace"),
                }

        inspect_res = api_client.exec_inspect(exec_id)
        exit_code = inspect_res.get("ExitCode", 0)
        if exit_code == 124:
            yield {
                "event": "output",
                "stream": "stderr",
                "data": f"\nCommand timed out after {safe_timeout}s.\n",
            }
        yield {"event": "done", "exit_code": exit_code}
    except Exception as e:
        yield {"event": "error", "message": f"Execution failed: {str(e)}", "exit_code": 1}


def dispatch_tool_call(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatches tool calls dynamically to their corresponding functions."""
    if tool_name == "list_workspace_files":
        return list_workspace_files(arguments.get("subdir", ""))
    elif tool_name == "read_workspace_file":
        kwargs: Dict[str, Any] = {}
        if arguments.get("start_line") is not None:
            kwargs["start_line"] = int(arguments["start_line"])
        if arguments.get("end_line") is not None:
            kwargs["end_line"] = int(arguments["end_line"])
        return read_workspace_file(arguments.get("filename", ""), **kwargs)
    elif tool_name == "write_workspace_file":
        return write_workspace_file(
            arguments.get("filename", ""),
            arguments.get("content", ""),
            auto_sync_java=arguments.get("auto_sync_java", True),
        )
    elif tool_name == "execute_sandbox_command":
        timeout = arguments.get("timeout_seconds", DEFAULT_EXEC_TIMEOUT_SECONDS)
        return execute_sandbox_command(arguments.get("command", ""), timeout_seconds=timeout)
    else:
        return {"error": f"Unknown tool: '{tool_name}'"}
