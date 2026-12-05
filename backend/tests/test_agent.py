# backend/tests/test_agent.py
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import agent
import approval_store
import tools
from agent_parsers import extract_clean_code, extract_json_tool_call, generate_unified_diff


def _mock_chat_completion(content: str = "", tool_calls=None):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(message=message)
    return SimpleNamespace(choices=[choice])


def _mock_tool_call(name: str, arguments_json: str, call_id: str = "call_123"):
    fn = SimpleNamespace(name=name, arguments=arguments_json)
    return SimpleNamespace(id=call_id, function=fn)


@pytest.fixture(autouse=True)
def isolated_approval_db(tmp_path, monkeypatch):
    """Routes SQLite approval storage to a temporary database per test."""
    test_db = tmp_path / "test_approvals.db"
    monkeypatch.setattr(approval_store, "DB_PATH", test_db)
    yield


# ---------------------------------------------------------------------------
# Test 1: Casual Chat Short-Circuit
# ---------------------------------------------------------------------------
@patch("agent.client")
def test_casual_chat_short_circuits_without_tools(mock_client):
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="CHAT"),
        _mock_chat_completion(content="Hey there! Ready to help with your code."),
    ]

    result = agent.handle_user_chat(message="yo", history=[], active_file="main.py")

    assert result["type"] == "message"
    assert "Ready to help" in result["content"]
    second_call_kwargs = mock_client.chat.completions.create.call_args_list[1].kwargs
    assert "tools" not in second_call_kwargs


# ---------------------------------------------------------------------------
# Test 2: Read-Before-Explain Integrity
# ---------------------------------------------------------------------------
@patch("agent.dispatch_tool_call")
@patch("agent.read_workspace_file")
@patch("agent.client")
def test_file_inspection_reads_explicit_filename(mock_client, mock_read_ws, mock_dispatch):
    mock_read_ws.return_value = {
        "content": "public class HelloWorld { public static boolean isPrime(int n) { return true; } }"
    }
    mock_dispatch.return_value = {
        "content": "public class HelloWorld { public static boolean isPrime(int n) { return true; } }"
    }

    tool_call = _mock_tool_call("read_workspace_file", '{"filename": "HelloWorld.java"}')
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="", tool_calls=[tool_call]),
        _mock_chat_completion(content="HelloWorld.java defines an isPrime method."),
    ]

    result = agent.handle_user_chat(
        message="explain what's written in HelloWorld.java file",
        history=[],
        active_file="main.py",
    )

    mock_read_ws.assert_called_once_with("HelloWorld.java")
    mock_dispatch.assert_called_once_with("read_workspace_file", {"filename": "HelloWorld.java"})
    assert result["type"] == "message"
    assert "isPrime" in result["content"]


# ---------------------------------------------------------------------------
# Test 3: Clean Code Extraction & Unified Diff Generation
# ---------------------------------------------------------------------------
def test_extract_clean_code_strips_fences_json_and_escapes():
    raw_leaked = '```python\n{"name": "write_workspace_file", "content": "def greet():\\n\\tprint(\\"hi\\")"}\n```'
    cleaned = extract_clean_code(raw_leaked)

    assert cleaned == 'def greet():\n    print("hi")'


def test_extract_json_tool_call_from_markdown_block():
    raw = 'Here is the tool call:\n```json\n{"name": "write_workspace_file", "arguments": {"filename": "app.py"}}\n```'
    parsed = extract_json_tool_call(raw)

    assert parsed is not None
    assert parsed["name"] == "write_workspace_file"


def test_generate_unified_diff_shows_line_changes():
    diff = generate_unified_diff("main.py", "print('old')\n", "print('new')\n")
    assert "--- a/main.py" in diff
    assert "+++ b/main.py" in diff
    assert "-print('old')" in diff
    assert "+print('new')" in diff


# ---------------------------------------------------------------------------
# Test 4: Write-Intent Routing, Unified Diff Payload & SQLite Persistence
# ---------------------------------------------------------------------------
@patch("agent.read_workspace_file")
@patch("agent.client")
def test_write_intent_reroutes_persists_and_attaches_diff(mock_client, mock_read_ws):
    mock_read_ws.return_value = {"content": "print(1)\n"}
    wrong_tool = _mock_tool_call("execute_sandbox_command", '{"command": "python3 main.py"}')

    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="", tool_calls=[wrong_tool]),
        _mock_chat_completion(content="```python\nprint(2, 3, 5)\n```"),
    ]

    result = agent.handle_user_chat(
        message="code to print first n prime numbers in main.py",
        history=[],
        active_file="HelloWorld.java",
    )

    assert result["type"] == "tool_approval_request"
    assert result["tool_name"] == "write_workspace_file"
    assert result["command"] == "main.py"
    assert "-print(1)" in result["diff"]
    assert "+print(2, 3, 5)" in result["diff"]

    # Verify record is persisted in SQLite
    stored = approval_store.pop_approval(result["approval_id"])
    assert stored is not None
    assert stored["tool_args"]["content"] == "print(2, 3, 5)"


# ---------------------------------------------------------------------------
# Test 5: Sandbox Command Guard & Approval Resolution
# ---------------------------------------------------------------------------
@patch("agent.dispatch_tool_call")
@patch("agent.read_workspace_file")
@patch("agent.client")
def test_sandbox_command_guard_prevents_language_hallucination(mock_client, mock_read_ws, mock_dispatch):
    mock_read_ws.return_value = {"content": "print('hello')"}
    hallucinated_tool = _mock_tool_call("execute_sandbox_command", '{"command": "java HelloWorld.java"}')

    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="", tool_calls=[hallucinated_tool]),
    ]

    result = agent.handle_user_chat(
        message="Run main.py in the container",
        history=[],
        active_file="main.py",
    )

    assert result["type"] == "tool_approval_request"
    assert result["command"] == "python3 main.py"
    assert "diff" not in result  # Command execution should not include a file diff

    mock_dispatch.return_value = {"output": "hello\n", "exit_code": 0}
    exec_res = agent.resolve_tool_approval(result["approval_id"], approved=True)

    mock_dispatch.assert_called_once_with("execute_sandbox_command", {"command": "python3 main.py"})
    assert exec_res["type"] == "executed"
    assert exec_res["execution_output"] == "hello\n"


# ---------------------------------------------------------------------------
# Test 6: Workspace Rename & Path Traversal Guard
# ---------------------------------------------------------------------------
def test_rename_workspace_file_valid_and_rejects_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "WORKSPACE_DIR", tmp_path)
    (tmp_path / "old.py").write_text("print('hi')\n", encoding="utf-8")

    res = tools.rename_workspace_file("old.py", "new.py")
    assert res["status"] == "success"
    assert res["old_filename"] == "old.py"
    assert res["new_filename"] == "new.py"
    assert not (tmp_path / "old.py").exists()
    assert (tmp_path / "new.py").read_text(encoding="utf-8") == "print('hi')\n"

    traversal_old = tools.rename_workspace_file("../outside.py", "safe.py")
    assert "Access denied" in traversal_old["error"]

    traversal_new = tools.rename_workspace_file("new.py", "../../evil.py")
    assert "Access denied" in traversal_new["error"]


# ---------------------------------------------------------------------------
# Test 7: Java Public Class Auto-Synchronization & Approval Propagation
# ---------------------------------------------------------------------------
def test_write_workspace_file_auto_renames_java_public_class(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "WORKSPACE_DIR", tmp_path)
    (tmp_path / "HelloWorld.java").write_text("public class HelloWorld {}\n", encoding="utf-8")

    java_code = "public class Main {\n    public static void main(String[] args) {}\n}\n"
    res = tools.write_workspace_file("HelloWorld.java", java_code)

    assert res["status"] == "success"
    assert res["filename"] == "Main.java"
    assert res["renamed_from"] == "HelloWorld.java"
    assert not (tmp_path / "HelloWorld.java").exists()
    assert (tmp_path / "Main.java").read_text(encoding="utf-8") == java_code


@patch("agent.dispatch_tool_call")
@patch("agent.read_workspace_file")
@patch("agent.client")
def test_resolve_tool_approval_propagates_java_auto_rename(
    mock_client, mock_read_ws, mock_dispatch
):
    mock_read_ws.return_value = {"content": "public class HelloWorld {}"}
    java_code = "public class Main { public static void main(String[] args) {} }"
    write_call = _mock_tool_call(
        "write_workspace_file",
        f'{{"filename": "HelloWorld.java", "content": "{java_code}"}}',
    )
    mock_client.chat.completions.create.side_effect = [
        _mock_chat_completion(content="ACTION"),
        _mock_chat_completion(content="", tool_calls=[write_call]),
    ]

    req = agent.handle_user_chat(
        message="Rename class to Main in HelloWorld.java",
        history=[],
        active_file="HelloWorld.java",
    )
    assert req["type"] == "tool_approval_request"

    mock_dispatch.return_value = {
        "status": "success",
        "filename": "Main.java",
        "renamed_from": "HelloWorld.java",
        "bytes_written": len(java_code),
    }
    exec_res = agent.resolve_tool_approval(req["approval_id"], approved=True)

    assert exec_res["type"] == "executed"
    assert exec_res["file_updated"] == "Main.java"
    assert exec_res["renamed_from"] == "HelloWorld.java"
    assert "Main.java" in exec_res["message"]