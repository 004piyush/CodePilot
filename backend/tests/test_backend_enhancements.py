# backend/tests/test_backend_enhancements.py
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import agent
import approval_store
import server
import tools
from agent_parsers import extract_mentioned_files, guard_sandbox_command


def _mock_chat_completion(content: str = "", tool_calls=None):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(message=message)
    return SimpleNamespace(choices=[choice])


def _mock_tool_call(name: str, arguments_json: str, call_id: str = "call_1"):
    fn = SimpleNamespace(name=name, arguments=arguments_json)
    return SimpleNamespace(id=call_id, function=fn)


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Isolates SQLite approval store and workspace directory per test."""
    test_db = tmp_path / "approvals.db"
    test_ws = tmp_path / "workspace"
    test_ws.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(approval_store, "DB_PATH", test_db)
    monkeypatch.setattr(tools, "WORKSPACE_DIR", test_ws)
    yield test_ws


# ---------------------------------------------------------------------------
# 1. Path Traversal & Workspace CRUD Tests
# ---------------------------------------------------------------------------
def test_workspace_blocks_path_traversal(isolated_env):
    assert "Access denied" in tools.read_workspace_file("../.env")["error"]
    assert "Access denied" in tools.write_workspace_file("../../evil.py", "x")["error"]
    assert "Access denied" in tools.delete_workspace_file("../secret.txt")["error"]


def test_workspace_list_sliced_read_rename_and_routes(isolated_env):
    save_res = server.save_file(
        server.WorkspaceSaveRequest(filename="src/helper.py", content="a = 1\nb = 2\nc = 3\n")
    )
    assert save_res["status"] == "success"

    list_res = server.list_files()
    assert "src/helper.py" in [f["filename"] for f in list_res["files"]]

    sliced = tools.read_workspace_file("src/helper.py", start_line=2, end_line=3)
    assert sliced["content"] == "b = 2\nc = 3"
    assert sliced["total_lines"] == 3

    get_res = server.get_file("src/helper.py")
    assert "b = 2" in get_res["content"]

    rename_res = server.rename_file(
        server.RenameRequest(old_filename="src/helper.py", new_filename="src/utils.py")
    )
    assert rename_res["new_filename"] == "src/utils.py"

    with pytest.raises(HTTPException) as exc_info:
        server.rename_file(server.RenameRequest(old_filename="../bad.py", new_filename="x.py"))
    assert exc_info.value.status_code == 403

    del_res = server.remove_file("src/utils.py")
    assert del_res["status"] == "deleted"


def test_build_execute_command_javascript_does_not_match_java():
    js_req = server.ExecuteRequest(code="console.log(1)", language="javascript", filename="hello.js")
    assert server._build_execute_command(js_req) == "node hello.js"

    java_req = server.ExecuteRequest(code="public class HelloWorld {}", language="java", filename="HelloWorld.java")
    assert server._build_execute_command(java_req) == "javac HelloWorld.java && java HelloWorld"


# ---------------------------------------------------------------------------
# 2. Sandbox Quoting, Timeout, & Auto-Recovery Tests
# ---------------------------------------------------------------------------
@patch("tools._mount_matches_workspace", return_value=True)
@patch("tools.docker.from_env")
def test_execute_sandbox_command_uses_safe_list_and_timeout(mock_docker_env, _mock_mount):
    mock_container = MagicMock()
    mock_container.status = "running"
    mock_container.exec_run.return_value = SimpleNamespace(
        exit_code=0,
        output=(b"42\n", b""),
    )
    mock_client = MagicMock()
    mock_client.containers.get.return_value = mock_container
    mock_docker_env.return_value = mock_client

    cmd = "python3 -c 'print(42)'"
    res = tools.execute_sandbox_command(cmd, timeout_seconds=10)

    assert res["exit_code"] == 0
    assert res["output"] == "42"
    mock_container.exec_run.assert_called_once_with(
        cmd=["timeout", "-k", "2", "10", "bash", "-c", cmd],
        workdir="/workspace",
        demux=True,
    )


@patch("tools._mount_matches_workspace", return_value=True)
@patch("tools.docker.from_env")
def test_execute_sandbox_command_reports_timeout_and_restarts_stopped(mock_docker_env, _mock_mount):
    mock_container = MagicMock()
    mock_container.status = "exited"

    def start_side_effect():
        mock_container.status = "running"

    mock_container.start.side_effect = start_side_effect
    mock_container.reload.side_effect = lambda: None
    mock_container.exec_run.return_value = SimpleNamespace(
        exit_code=124,
        output=(b"", b""),
    )

    mock_client = MagicMock()
    mock_client.containers.get.return_value = mock_container
    mock_docker_env.return_value = mock_client

    res = tools.execute_sandbox_command("while true; do :; done", timeout_seconds=5)

    mock_container.start.assert_called_once()
    assert res["exit_code"] == 124
    assert "Command timed out after 5s" in res["error"]


# ---------------------------------------------------------------------------
# 3. Command Guard & Mentioned Files Tests
# ---------------------------------------------------------------------------
def test_extract_mentioned_files_supports_nested_and_configs():
    msg = "Check src/app.py, pyproject.toml, and utils/helper.js vs src/app.py"
    assert extract_mentioned_files(msg) == [
        "src/app.py",
        "pyproject.toml",
        "utils/helper.js",
    ]


def test_guard_sandbox_command_preserves_flags_and_compiles_java():
    assert (
        guard_sandbox_command("pytest test_app.py -v", "run pytest test_app.py -v", ["test_app.py"])
        == "pytest test_app.py -v"
    )
    assert (
        guard_sandbox_command("javac HelloWorld.java", "run HelloWorld.java", ["HelloWorld.java"])
        == "javac HelloWorld.java && java HelloWorld"
    )
    assert (
        guard_sandbox_command("python3 foo.py", "run src/Main.java", ["src/Main.java"])
        == "javac src/Main.java && java -cp src Main"
    )


# ---------------------------------------------------------------------------
# 4. Post-Approval Follow-up & Transient Docker Retry Tests
# ---------------------------------------------------------------------------
@patch("agent.dispatch_tool_call")
@patch("agent.client")
def test_approval_retained_on_transient_docker_error_and_retries(mock_client, mock_dispatch):
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(
            content="",
            tool_calls=[_mock_tool_call("execute_sandbox_command", '{"command": "python3 main.py"}')],
        ),
    ]

    req_res = agent.handle_user_chat("Run main.py", history=[], active_file="main.py")
    approval_id = req_res["approval_id"]

    mock_dispatch.return_value = {
        "exit_code": 1,
        "output": "",
        "error": "Sandbox container is not running. Ensure 'codepilot-runner' is active.",
    }
    first_try = agent.resolve_tool_approval(approval_id, approved=True)
    assert first_try["type"] == "error"
    assert first_try["retryable"] is True

    mock_dispatch.return_value = {"exit_code": 0, "output": "ok\n", "error": None}
    second_try = agent.resolve_tool_approval(approval_id, approved=True)
    assert second_try["type"] == "executed"
    assert second_try["execution_output"] == "ok\n"
    assert approval_store.get_approval(approval_id) is None


@patch("agent.dispatch_tool_call")
@patch("agent.client")
def test_post_exec_followup_explains_error(mock_client, mock_dispatch):
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(
            content="",
            tool_calls=[_mock_tool_call("execute_sandbox_command", '{"command": "python3 main.py"}')],
        ),
        _mock_chat_completion(content="NameError occurred because variable x is undefined."),
    ]

    req_res = agent.handle_user_chat("Run main.py", history=[], active_file="main.py")
    mock_dispatch.return_value = {
        "exit_code": 1,
        "output": "NameError: name 'x' is not defined",
        "error": "NameError: name 'x' is not defined",
    }

    exec_res = agent.resolve_tool_approval(req_res["approval_id"], approved=True)
    assert exec_res["type"] == "executed"
    assert exec_res["exit_code"] == 1
    assert "NameError" in exec_res["assistant_summary"]


@patch("agent.dispatch_tool_call")
@patch("agent.client")
def test_write_and_run_stages_followup_approval(mock_client, mock_dispatch, isolated_env):
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(
            content="",
            tool_calls=[
                _mock_tool_call(
                    "write_workspace_file",
                    '{"filename": "main.py", "content": "print(123)"}',
                )
            ],
        ),
        _mock_chat_completion(
            content="",
            tool_calls=[
                _mock_tool_call(
                    "execute_sandbox_command",
                    '{"command": "python3 main.py"}',
                    call_id="call_2",
                )
            ],
        ),
    ]

    req_res = agent.handle_user_chat("Write print(123) to main.py and run it", history=[], active_file="main.py")
    mock_dispatch.return_value = {"status": "success", "filename": "main.py", "bytes_written": 10}

    exec_res = agent.resolve_tool_approval(req_res["approval_id"], approved=True)
    assert exec_res["type"] == "executed"
    assert exec_res["follow_up"]["type"] == "tool_approval_request"
    assert exec_res["follow_up"]["tool_name"] == "execute_sandbox_command"
    assert exec_res["follow_up"]["command"] == "python3 main.py"


# ---------------------------------------------------------------------------
# 5. Multi-File Context Attachment Test
# ---------------------------------------------------------------------------
@patch("agent.client")
def test_multi_file_context_attaches_multiple_mentioned_files(mock_client, isolated_env):
    tools.write_workspace_file("utils.py", "def add(a, b): return a + b\n")
    tools.write_workspace_file("main.py", "print(1)\n")

    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="Both files inspected."),
    ]

    agent.handle_user_chat("Compare utils.py and main.py", history=[], active_file="main.py")

    second_call_messages = mock_client.chat.completions.create.call_args_list[1].kwargs["messages"]
    user_msg = second_call_messages[-1]["content"]
    assert "[Context: File 'utils.py']" in user_msg
    assert "[Context: File 'main.py']" in user_msg


# ---------------------------------------------------------------------------
# 6. Health Check & SSE Streaming Tests
# ---------------------------------------------------------------------------
@patch("server.check_ollama_health")
@patch("server.get_sandbox_health")
def test_health_reports_degraded_and_ok(mock_sandbox_health, mock_ollama_health):
    mock_sandbox_health.return_value = {
        "docker_connected": True,
        "container_running": False,
        "container_name": "codepilot-runner",
        "error": "stopped",
    }
    mock_ollama_health.return_value = False
    degraded = server.health_check()
    assert degraded["status"] == "degraded"
    assert degraded["container_running"] is False
    assert degraded["ollama_reachable"] is False

    mock_sandbox_health.return_value["container_running"] = True
    mock_ollama_health.return_value = True
    healthy = server.health_check()
    assert healthy["status"] == "ok"
    assert healthy["ollama_reachable"] is True


@patch("agent.client")
def test_chat_stream_emits_status_tokens_and_result(mock_client):
    stream_chunks = [
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello "))]),
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="world!"))]),
    ]
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="CHAT"),
        iter(stream_chunks),
    ]

    events = list(agent.stream_user_chat("hi", history=[]))
    event_types = [e["event"] for e in events]
    assert "status" in event_types
    assert "token" in event_types
    assert events[-1]["event"] == "result"
    assert events[-1]["data"]["content"] == "Hello world!"


# ---------------------------------------------------------------------------
# 7. Settings Support: Models Listing, Sandbox Reset & Runtime Overrides
# ---------------------------------------------------------------------------
def test_list_ollama_models_queries_tags_and_falls_back():
    fake_resp = MagicMock()
    fake_resp.status = 200
    fake_resp.read.return_value = b'{"models": [{"name": "codellama:7b"}]}'
    fake_resp.__enter__.return_value = fake_resp

    with patch("agent.urllib.request.urlopen", return_value=fake_resp):
        res = agent.list_ollama_models()
    assert res["fallback"] is False
    assert "codellama:7b" in res["models"]
    assert agent.MODEL_NAME in res["models"]

    with patch("agent.urllib.request.urlopen", side_effect=OSError("offline")):
        fb = agent.list_ollama_models()
    assert fb["fallback"] is True
    assert fb["models"] == [agent.MODEL_NAME]


@patch("tools.ensure_sandbox_container")
@patch("tools.docker.from_env")
def test_reset_sandbox_container_recreates_container(mock_docker_env, mock_ensure):
    mock_existing = MagicMock()
    mock_client = MagicMock()
    mock_client.containers.get.return_value = mock_existing
    mock_docker_env.return_value = mock_client
    mock_ensure.return_value = SimpleNamespace(name="codepilot-runner")

    res = tools.reset_sandbox_container()
    assert res["status"] == "ok"
    assert res["container_name"] == "codepilot-runner"
    assert mock_existing.remove.called
    mock_ensure.assert_called_once_with(auto_create=True)


def test_write_workspace_file_respects_auto_sync_java_false(isolated_env):
    res = tools.write_workspace_file(
        "CustomName.java",
        "public class Main { public static void main(String[] args) {} }\n",
        auto_sync_java=False,
    )
    assert res["filename"] == "CustomName.java"
    assert "renamed_from" not in res
    assert (isolated_env / "CustomName.java").exists()


@patch("agent.client")
def test_handle_user_chat_uses_runtime_model_and_temperature(mock_client):
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="Checked."),
    ]
    agent.handle_user_chat(
        "Check workspace",
        history=[],
        model_name="qwen2.5-coder:7b",
        temperature=0.6,
    )
    second_kwargs = mock_client.chat.completions.create.call_args_list[1].kwargs
    assert second_kwargs["model"] == "qwen2.5-coder:7b"
    assert second_kwargs["temperature"] == 0.6


# ---------------------------------------------------------------------------
# 8. Accuracy Refinements: Escapes, Intent Context, Multi-Step & Model Preservation
# ---------------------------------------------------------------------------
def test_extract_clean_code_preserves_multiline_string_escapes():
    code = 'def show():\n    print("line1\\nline2\\t!")\n'
    cleaned = agent.extract_clean_code(f"```python\n{code}```")
    assert cleaned == 'def show():\n    print("line1\\nline2\\t!")'


def test_classify_intent_passes_context_and_overrides_clear_actions():
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_chat_completion(content="CHAT")

    decision = agent.classify_intent(
        "explain main.py",
        mock_client,
        "qwen2.5-coder:1.5b",
        history=[{"role": "user", "content": "hi"}],
        active_file="HelloWorld.java",
    )
    assert decision == "ACTION"
    sent_user_msg = mock_client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert "[Active file: HelloWorld.java]" in sent_user_msg
    assert "[Previous user: hi]" in sent_user_msg


def test_guard_sandbox_command_uses_active_file_fallback():
    assert (
        guard_sandbox_command("python3 main.py", "run it", [], active_file="HelloWorld.java")
        == "javac HelloWorld.java && java HelloWorld"
    )
    assert (
        guard_sandbox_command("", "run it", [], active_file="app.py")
        == "python3 app.py"
    )


@patch("agent.read_workspace_file")
@patch("agent.client")
def test_chained_write_and_run_reroutes_to_write_first(mock_client, mock_read_ws):
    mock_read_ws.return_value = {"content": ""}
    wrong_tool = _mock_tool_call("execute_sandbox_command", '{"command": "python3 main.py"}')

    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="", tool_calls=[wrong_tool]),
        _mock_chat_completion(content="```python\nprint(7)\n```"),
    ]

    res = agent.handle_user_chat(
        "write a prime check in main.py and run it",
        history=[],
        active_file="main.py",
    )
    assert res["type"] == "tool_approval_request"
    assert res["tool_name"] == "write_workspace_file"
    assert res["command"] == "main.py"


@patch("agent.dispatch_tool_call")
@patch("agent.client")
def test_bounded_multistep_tool_loop_list_read_then_write(mock_client, mock_dispatch, isolated_env):
    tools.write_workspace_file("utils.py", "def add(a, b):\n    return a + b\n")
    mock_dispatch.side_effect = [
        {"files": [{"filename": "utils.py"}], "count": 1},
        {"filename": "utils.py", "content": "def add(a, b):\n    return a + b\n"},
    ]

    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="", tool_calls=[_mock_tool_call("list_workspace_files", "{}", "c1")]),
        _mock_chat_completion(
            content="",
            tool_calls=[_mock_tool_call("read_workspace_file", '{"filename": "utils.py"}', "c2")],
        ),
        _mock_chat_completion(
            content="",
            tool_calls=[
                _mock_tool_call(
                    "write_workspace_file",
                    '{"filename": "utils.py", "content": "def add(a, b):\\n    return a + b\\n\\ndef mul(a, b):\\n    return a * b\\n"}',
                    "c3",
                )
            ],
        ),
    ]

    res = agent.handle_user_chat("Inspect files and add mul to utils.py", history=[])
    assert res["type"] == "tool_approval_request"
    assert res["tool_name"] == "write_workspace_file"
    assert res["command"] == "utils.py"
    assert mock_dispatch.call_count == 2


@patch("agent.dispatch_tool_call")
@patch("agent.client")
def test_post_exec_followup_preserves_runtime_model(mock_client, mock_dispatch):
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(
            content="",
            tool_calls=[_mock_tool_call("execute_sandbox_command", '{"command": "python3 main.py"}')],
        ),
        _mock_chat_completion(content="SyntaxError on line 1."),
    ]

    req_res = agent.handle_user_chat(
        "Run main.py",
        history=[],
        active_file="main.py",
        model_name="qwen2.5-coder:1.5b-instruct",
    )
    mock_dispatch.return_value = {"exit_code": 1, "output": "SyntaxError", "error": "SyntaxError"}

    exec_res = agent.resolve_tool_approval(req_res["approval_id"], approved=True)
    assert "SyntaxError" in exec_res["assistant_summary"]
    followup_kwargs = mock_client.chat.completions.create.call_args_list[2].kwargs
    assert followup_kwargs["model"] == "qwen2.5-coder:1.5b-instruct"
