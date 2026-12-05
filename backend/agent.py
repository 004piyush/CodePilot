# backend/agent.py
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from urllib.parse import urlparse
import urllib.request

from dotenv import load_dotenv
from openai import OpenAI

from tools import (
    SENSITIVE_TOOLS,
    dispatch_tool_call,
    list_workspace_files,
    read_workspace_file,
)
from agent_prompts import (
    CASUAL_CHAT_SYSTEM_PROMPT,
    OLLAMA_TOOLS,
    POST_EXEC_FOLLOWUP_PROMPT,
    SYSTEM_INSTRUCTION,
)
from agent_parsers import (
    classify_intent,
    extract_clean_code,
    extract_json_tool_call,
    extract_mentioned_files,
    generate_unified_diff,
    guard_sandbox_command,
    infer_default_filename,
    needs_post_exec_followup,
    trim_file_context,
)
from approval_store import _serialize_choice_message, delete_approval, get_approval, save_approval

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:1.5b")
MAX_CONTEXT_FILES = 3
MAX_TOTAL_CONTEXT_CHARS = 4500
MAX_HISTORY_MESSAGES = 10
MAX_HISTORY_CHARS = 3000
MAX_TOOL_STEPS = 3
MAX_TOOL_RESULT_CHARS = 4500

client = OpenAI(
    base_url=OLLAMA_BASE_URL,
    api_key="ollama",
    timeout=60.0,
)


def check_ollama_health(timeout_seconds: float = 1.5) -> bool:
    """Checks whether the configured Ollama endpoint is reachable."""
    parsed = urlparse(OLLAMA_BASE_URL)
    base = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else "http://localhost:11434"
    url = f"{base}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout_seconds) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def list_ollama_models(timeout_seconds: float = 2.0) -> Dict[str, Any]:
    """Queries Ollama /api/tags for available local models, falling back to MODEL_NAME."""
    parsed = urlparse(OLLAMA_BASE_URL)
    base = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else "http://localhost:11434"
    url = f"{base}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout_seconds) as resp:
            if 200 <= resp.status < 300:
                payload = json.loads(resp.read().decode("utf-8"))
                models = [
                    m["name"]
                    for m in payload.get("models", [])
                    if isinstance(m, dict) and m.get("name")
                ]
                if models:
                    if MODEL_NAME not in models:
                        models.append(MODEL_NAME)
                    return {
                        "models": models,
                        "default_model": MODEL_NAME,
                        "fallback": False,
                    }
    except Exception:
        pass

    return {
        "models": [MODEL_NAME],
        "default_model": MODEL_NAME,
        "fallback": True,
    }


def _clean_history(
    history: List[Dict[str, str]],
    max_messages: int = MAX_HISTORY_MESSAGES,
    max_chars: int = MAX_HISTORY_CHARS,
) -> List[Dict[str, str]]:
    """Filters internal UI status logs and bounds history so the 1.5B model stays focused."""
    cleaned: List[Dict[str, str]] = []
    skip_markers = (
        "Approval needed",
        "Action was rejected",
        "Action was cancelled",
        "Successfully updated",
        "Executed `",
    )
    for msg in history:
        content_text = msg.get("content") or msg.get("text", "")
        if not content_text or any(skip in content_text for skip in skip_markers):
            continue
        cleaned.append({
            "role": "assistant" if msg.get("role") in ["assistant", "model"] else "user",
            "content": content_text,
        })

    if len(cleaned) > max_messages:
        cleaned = cleaned[-max_messages:]

    bounded: List[Dict[str, str]] = []
    total_chars = 0
    for item in reversed(cleaned):
        item_len = len(item["content"])
        if bounded and total_chars + item_len > max_chars:
            break
        bounded.append(item)
        total_chars += item_len
    bounded.reverse()
    return bounded


def _build_context_prompt(
    message: str,
    mentioned_files: List[str],
    active_file: Optional[str],
) -> str:
    """Attaches up to MAX_CONTEXT_FILES relevant files plus a compact workspace file list."""
    blocks: List[str] = []

    try:
        listing = list_workspace_files()
        file_entries = listing.get("files") if isinstance(listing, dict) else None
        if file_entries:
            names = [f["filename"] for f in file_entries[:25]]
            blocks.append("[Workspace Files]: " + ", ".join(names))
    except Exception:
        pass

    targets: List[str] = []
    for fname in mentioned_files[:MAX_CONTEXT_FILES]:
        if fname not in targets:
            targets.append(fname)
    if not targets and active_file:
        targets.append(active_file)

    used_chars = 0
    for target in targets:
        if used_chars >= MAX_TOTAL_CONTEXT_CHARS:
            break
        file_data = read_workspace_file(target)
        raw_content = file_data.get("content", "") if isinstance(file_data, dict) else ""
        if raw_content.strip():
            remaining = MAX_TOTAL_CONTEXT_CHARS - used_chars
            compact_code = trim_file_context(raw_content, max_chars=min(3500, remaining))
            used_chars += len(compact_code)
            blocks.append(f"[Context: File '{target}']\n```{target}\n{compact_code}\n```")

    if not blocks:
        return message
    return "\n\n".join(blocks) + f"\n\n{message}"


def _extract_tool_call(
    choice: Any,
    message: str,
    messages: List[Dict[str, Any]],
    mentioned_files: List[str],
    active_file: Optional[str],
    model_name: Optional[str] = None,
    auto_sync_java: bool = True,
    allow_write_reroute: bool = True,
) -> Tuple[Optional[str], Dict[str, Any], str]:
    """Parses structured or text-emitted tool calls and applies write/run intent guards."""
    active_model = (model_name or "").strip() or MODEL_NAME
    msg_lower = message.lower()
    tool_name: Optional[str] = None
    tool_args: Dict[str, Any] = {}
    tool_call_id = "ollama-call"

    # Case 1: Standard structured tool_calls
    if getattr(choice, "tool_calls", None):
        tool_call = choice.tool_calls[0]
        tool_call_id = tool_call.id
        tool_name = tool_call.function.name
        try:
            tool_args = json.loads(tool_call.function.arguments)
        except Exception:
            tool_args = {}

    # Case 2: JSON emitted inside markdown or string content
    elif getattr(choice, "content", None):
        parsed = extract_json_tool_call(choice.content)
        if parsed and isinstance(parsed, dict):
            incoming_name = parsed.get("name")
            if incoming_name in {
                "list_workspace_files",
                "read_workspace_file",
                "write_workspace_file",
                "execute_sandbox_command",
            }:
                tool_name = incoming_name
                tool_args = parsed.get("arguments") or parsed.get("parameters") or {}

        # Case 3: Raw code block generated without explicit tool call
        elif "```" in choice.content and (active_file or mentioned_files):
            read_phrases = [
                "what's",
                "whats",
                "explain",
                "read",
                "show",
                "tell me",
                "display",
                "how ",
                "why ",
                "what if",
                "should i",
                "can i",
                "example",
                "describe",
                "summarize",
            ]
            is_read_query = any(phrase in msg_lower for phrase in read_phrases)
            edit_keywords = ["write", "edit", "update", "add", "replace", "create", "insert", "modify", "code"]

            if any(kw in msg_lower for kw in edit_keywords) and not is_read_query:
                code_match = re.search(r"```(?:\w+)?\n?(.*?)```", choice.content, re.DOTALL)
                if code_match:
                    extracted_code = code_match.group(1).strip()
                    if extracted_code:
                        tool_name = "write_workspace_file"
                        target_f = mentioned_files[0] if mentioned_files else active_file
                        tool_args = {"filename": target_f, "content": extracted_code}

    write_indicators = ["code to", "write", "create", "implement", "add function", "add method", "generate"]
    is_write_intent = any(ind in msg_lower for ind in write_indicators)
    is_chained_write_run = any(
        phrase in msg_lower
        for phrase in ("and run", "then run", "and execute", "then execute", "and test", "then test")
    )
    creates_test_noun = bool(
        re.search(r"\b(?:write|create|add|generate)\s+(?:a\s+|an\s+|unit\s+)?tests?\b", msg_lower)
    )
    is_explicit_run = any(
        re.search(rf"\b{cmd_word}\b", msg_lower)
        for cmd_word in ("run", "execute", "start", "compile")
    ) or (bool(re.search(r"\btest\b", msg_lower)) and not creates_test_noun)

    # Fallback: User requested execution, but the 1.5B model omitted tool_name
    if not tool_name and not is_write_intent and re.search(r"\b(run|execute|compile)\b", msg_lower):
        guarded = guard_sandbox_command("", msg_lower, mentioned_files, active_file)
        if guarded:
            tool_name = "execute_sandbox_command"
            tool_args = {"command": guarded}

    # Intent Re-routing: User wants code written (or written first, then run), not only executed.
    # Disabled during post-write follow-ups so a chained "and run" command is not rerouted back to a write.
    if (
        allow_write_reroute
        and is_write_intent
        and (not is_explicit_run or is_chained_write_run)
        and tool_name == "execute_sandbox_command"
    ):
        target_f = (
            mentioned_files[0]
            if mentioned_files
            else infer_default_filename(message, active_file)
        )
        tool_name = "write_workspace_file"
        tool_args = {"filename": target_f, "content": ""}

        code_gen_res = client.chat.completions.create(
            model=active_model,
            messages=messages + [{
                "role": "system",
                "content": f"Generate the full code for: {message}. Return ONLY the raw code inside a markdown block.",
            }],
            temperature=0.1,
            extra_body={"keep_alive": "30m"},
        )
        code_text = code_gen_res.choices[0].message.content or ""
        code_match = re.search(r"```(?:\w+)?\n?(.*?)```", code_text, re.DOTALL)
        tool_args["content"] = code_match.group(1).strip() if code_match else code_text.strip()

    # Normalize file write arguments
    if tool_name == "write_workspace_file":
        raw_content = (
            tool_args.get("content")
            or tool_args.get("new_content")
            or tool_args.get("code")
            or ""
        )
        cleaned_content = extract_clean_code(raw_content)
        target_file = (
            tool_args.get("filename")
            or tool_args.get("file_path")
            or (mentioned_files[0] if mentioned_files else None)
            or infer_default_filename(message, active_file, cleaned_content)
        )
        tool_args["filename"] = target_file
        tool_args["content"] = cleaned_content
        if not auto_sync_java:
            tool_args["auto_sync_java"] = False

    # Sandbox Command Guard: prevent target/language hallucination
    if tool_name == "execute_sandbox_command":
        cmd = tool_args.get("command", "").strip()
        tool_args["command"] = guard_sandbox_command(cmd, msg_lower, mentioned_files, active_file)

    return tool_name, tool_args, tool_call_id


def _stage_tool_approval(
    tool_call_id: str,
    tool_name: str,
    tool_args: Dict[str, Any],
    messages: List[Dict[str, Any]],
    choice: Any,
    user_message: str,
    mentioned_files: List[str],
    active_file: Optional[str],
    model_name: Optional[str] = None,
    temperature: Optional[float] = None,
    auto_sync_java: bool = True,
) -> Dict[str, Any]:
    """Persists a pending sensitive action and constructs the HITL approval payload."""
    approval_id = str(uuid.uuid4())
    command_desc = tool_args.get("command", "") or tool_args.get("filename", "")
    diff_text = None

    if tool_name == "write_workspace_file":
        target_fname = tool_args.get("filename", "")
        existing_data = read_workspace_file(target_fname)
        existing_content = existing_data.get("content", "") if isinstance(existing_data, dict) else ""
        diff_text = generate_unified_diff(
            target_fname, existing_content, tool_args.get("content", "")
        )

    save_approval(
        approval_id,
        {
            "tool_call_id": tool_call_id,
            "tool_name": tool_name,
            "tool_args": tool_args,
            "messages": messages,
            "choice_message": choice,
            "user_message": user_message,
            "mentioned_files": mentioned_files,
            "active_file": active_file,
            "model_name": (model_name or "").strip() or MODEL_NAME,
            "temperature": temperature,
            "auto_sync_java": auto_sync_java,
        },
    )

    response_payload: Dict[str, Any] = {
        "type": "tool_approval_request",
        "approval_id": approval_id,
        "tool_name": tool_name,
        "command": command_desc,
        "message": f"Approval needed to execute `{tool_name}` on `{command_desc}`:",
    }
    if diff_text is not None:
        response_payload["diff"] = diff_text

    return response_payload


def _run_casual_chat(message: str, model_name: Optional[str] = None) -> str:
    active_model = (model_name or "").strip() or MODEL_NAME
    res = client.chat.completions.create(
        model=active_model,
        messages=[
            {"role": "system", "content": CASUAL_CHAT_SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ],
        temperature=0.3,
        max_tokens=60,
        extra_body={"keep_alive": "30m"},
    )
    reply = res.choices[0].message.content or "You're welcome! Let me know what you'd like to do next."
    if "```" in reply:
        reply = re.sub(r"```.*?```", "", reply, flags=re.DOTALL).strip()
        if not reply:
            reply = "You're welcome! Ready for your next command."
    return reply


def _format_tool_result_content(tool_result: Dict[str, Any]) -> str:
    """Serializes tool output while keeping oversized read results within model budget."""
    serialized = json.dumps(tool_result)
    if len(serialized) <= MAX_TOOL_RESULT_CHARS:
        return serialized
    if isinstance(tool_result, dict) and isinstance(tool_result.get("content"), str):
        trimmed_copy = dict(tool_result)
        trimmed_copy["content"] = trim_file_context(
            tool_result["content"], max_chars=MAX_TOOL_RESULT_CHARS - 250
        )
        trimmed_copy["truncated"] = True
        return json.dumps(trimmed_copy)
    return serialized[:MAX_TOOL_RESULT_CHARS]


def handle_user_chat(
    message: str,
    history: List[Dict[str, str]],
    active_file: Optional[str] = None,
    model_name: Optional[str] = None,
    temperature: Optional[float] = None,
    auto_sync_java: bool = True,
) -> Dict[str, Any]:
    active_model = (model_name or "").strip() or MODEL_NAME
    active_temp = 0.1 if temperature is None else max(0.0, min(0.8, float(temperature)))
    cleaned_history = _clean_history(history)

    # 1. Dynamic intent classification
    intent = classify_intent(
        message,
        client,
        active_model,
        history=cleaned_history,
        active_file=active_file,
    )
    if intent != "ACTION":
        return {"type": "message", "content": _run_casual_chat(message, active_model)}

    # 2. Actionable context setup
    messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_INSTRUCTION}]
    messages.extend(cleaned_history)

    mentioned_files = extract_mentioned_files(message)
    user_prompt = _build_context_prompt(message, mentioned_files, active_file)
    messages.append({"role": "user", "content": user_prompt})

    # 3. Bounded multi-step tool loop (read/list tools execute immediately; sensitive tools pause for HITL)
    seen_readonly_calls = set()
    last_content: Optional[str] = None

    for _ in range(MAX_TOOL_STEPS):
        response = client.chat.completions.create(
            model=active_model,
            messages=messages,
            tools=OLLAMA_TOOLS,
            tool_choice="auto",
            temperature=active_temp,
            extra_body={"keep_alive": "30m"},
        )
        choice = response.choices[0].message
        last_content = choice.content

        tool_name, tool_args, tool_call_id = _extract_tool_call(
            choice,
            message,
            messages,
            mentioned_files,
            active_file,
            model_name=active_model,
            auto_sync_java=auto_sync_java,
        )

        if not tool_name:
            return {
                "type": "message",
                "content": choice.content or "I have processed your request.",
            }

        if tool_name in SENSITIVE_TOOLS:
            return _stage_tool_approval(
                tool_call_id=tool_call_id,
                tool_name=tool_name,
                tool_args=tool_args,
                messages=messages,
                choice=choice,
                user_message=message,
                mentioned_files=mentioned_files,
                active_file=active_file,
                model_name=active_model,
                temperature=active_temp,
                auto_sync_java=auto_sync_java,
            )

        call_signature = (tool_name, json.dumps(tool_args, sort_keys=True))
        if call_signature in seen_readonly_calls:
            break
        seen_readonly_calls.add(call_signature)

        tool_result = dispatch_tool_call(tool_name, tool_args)
        messages.append(_serialize_choice_message(choice))
        messages.append({
            "role": "tool",
            "tool_call_id": tool_call_id,
            "content": _format_tool_result_content(tool_result),
        })

    followup = client.chat.completions.create(
        model=active_model,
        messages=messages,
        temperature=0.2 if temperature is None else active_temp,
        extra_body={"keep_alive": "30m"},
    )
    return {
        "type": "message",
        "content": followup.choices[0].message.content or last_content or "Done.",
    }


def stream_user_chat(
    message: str,
    history: List[Dict[str, str]],
    active_file: Optional[str] = None,
    model_name: Optional[str] = None,
    temperature: Optional[float] = None,
    auto_sync_java: bool = True,
) -> Iterator[Dict[str, Any]]:
    """Streaming variant of handle_user_chat yielding status, token, and final result events."""
    active_model = (model_name or "").strip() or MODEL_NAME
    active_temp = 0.1 if temperature is None else max(0.0, min(0.8, float(temperature)))
    cleaned_history = _clean_history(history)

    yield {"event": "status", "stage": "classifying"}
    intent = classify_intent(
        message,
        client,
        active_model,
        history=cleaned_history,
        active_file=active_file,
    )

    if intent != "ACTION":
        yield {"event": "status", "stage": "responding"}
        collected: List[str] = []
        stream = client.chat.completions.create(
            model=active_model,
            messages=[
                {"role": "system", "content": CASUAL_CHAT_SYSTEM_PROMPT},
                {"role": "user", "content": message},
            ],
            temperature=0.3,
            max_tokens=60,
            stream=True,
            extra_body={"keep_alive": "30m"},
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                collected.append(delta)
                yield {"event": "token", "content": delta}

        reply = "".join(collected).strip() or "You're welcome! Let me know what you'd like to do next."
        if "```" in reply:
            reply = re.sub(r"```.*?```", "", reply, flags=re.DOTALL).strip() or "You're welcome! Ready for your next command."
        yield {"event": "result", "data": {"type": "message", "content": reply}}
        return

    yield {"event": "status", "stage": "reading_context"}
    messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_INSTRUCTION}]
    messages.extend(cleaned_history)
    mentioned_files = extract_mentioned_files(message)
    messages.append({"role": "user", "content": _build_context_prompt(message, mentioned_files, active_file)})

    seen_readonly_calls = set()
    for _ in range(MAX_TOOL_STEPS):
        yield {"event": "status", "stage": "thinking"}
        response = client.chat.completions.create(
            model=active_model,
            messages=messages,
            tools=OLLAMA_TOOLS,
            tool_choice="auto",
            temperature=active_temp,
            extra_body={"keep_alive": "30m"},
        )
        choice = response.choices[0].message

        tool_name, tool_args, tool_call_id = _extract_tool_call(
            choice,
            message,
            messages,
            mentioned_files,
            active_file,
            model_name=active_model,
            auto_sync_java=auto_sync_java,
        )

        if not tool_name:
            content = choice.content or "I have processed your request."
            yield {"event": "token", "content": content}
            yield {"event": "result", "data": {"type": "message", "content": content}}
            return

        if tool_name in SENSITIVE_TOOLS:
            yield {"event": "status", "stage": "preparing_approval"}
            payload = _stage_tool_approval(
                tool_call_id=tool_call_id,
                tool_name=tool_name,
                tool_args=tool_args,
                messages=messages,
                choice=choice,
                user_message=message,
                mentioned_files=mentioned_files,
                active_file=active_file,
                model_name=active_model,
                temperature=active_temp,
                auto_sync_java=auto_sync_java,
            )
            yield {"event": "result", "data": payload}
            return

        call_signature = (tool_name, json.dumps(tool_args, sort_keys=True))
        if call_signature in seen_readonly_calls:
            break
        seen_readonly_calls.add(call_signature)

        yield {"event": "status", "stage": f"running_{tool_name}"}
        tool_result = dispatch_tool_call(tool_name, tool_args)
        messages.append(_serialize_choice_message(choice))
        messages.append({
            "role": "tool",
            "tool_call_id": tool_call_id,
            "content": _format_tool_result_content(tool_result),
        })

    yield {"event": "status", "stage": "responding"}
    collected = []
    stream = client.chat.completions.create(
        model=active_model,
        messages=messages,
        temperature=0.2 if temperature is None else active_temp,
        stream=True,
        extra_body={"keep_alive": "30m"},
    )
    for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
        if delta:
            collected.append(delta)
            yield {"event": "token", "content": delta}

    final_text = "".join(collected).strip() or "Done."
    yield {"event": "result", "data": {"type": "message", "content": final_text}}


def _run_post_exec_followup(
    pending: Dict[str, Any],
    exec_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Runs an optional AI follow-up turn after approved tool execution."""
    active_model = (pending.get("model_name") or "").strip() or MODEL_NAME
    auto_sync_java = pending.get("auto_sync_java", True)
    raw_temp = pending.get("temperature")
    active_temp = 0.1 if raw_temp is None else max(0.0, min(0.8, float(raw_temp)))

    messages = list(pending["messages"])
    messages.append(pending["choice_message"])
    messages.append({
        "role": "tool",
        "tool_call_id": pending["tool_call_id"],
        "content": json.dumps(exec_result),
    })
    messages.append({"role": "system", "content": POST_EXEC_FOLLOWUP_PROMPT})

    followup_res = client.chat.completions.create(
        model=active_model,
        messages=messages,
        tools=OLLAMA_TOOLS,
        tool_choice="auto",
        temperature=active_temp,
        extra_body={"keep_alive": "30m"},
    )
    followup_choice = followup_res.choices[0].message
    user_message = pending.get("user_message", "")
    mentioned_files = pending.get("mentioned_files") or extract_mentioned_files(user_message)
    active_file = pending.get("active_file")

    next_tool, next_args, next_call_id = _extract_tool_call(
        followup_choice,
        user_message,
        messages,
        mentioned_files,
        active_file,
        model_name=active_model,
        auto_sync_java=auto_sync_java,
        allow_write_reroute=pending.get("tool_name") != "write_workspace_file",
    )

    if next_tool and next_tool in SENSITIVE_TOOLS:
        # Guard against proposing the exact same command/file write in a loop
        if next_tool != pending["tool_name"] or next_args != pending["tool_args"]:
            staged = _stage_tool_approval(
                tool_call_id=next_call_id,
                tool_name=next_tool,
                tool_args=next_args,
                messages=messages,
                choice=followup_choice,
                user_message=user_message,
                mentioned_files=mentioned_files,
                active_file=active_file,
                model_name=active_model,
                temperature=raw_temp,
                auto_sync_java=auto_sync_java,
            )
            return {"follow_up": staged}

    summary_text = (followup_choice.content or "").strip()
    if summary_text:
        return {"assistant_summary": summary_text}
    return {}


def resolve_tool_approval(
    approval_id: str,
    approved: bool,
    include_followup: bool = True,
) -> Dict[str, Any]:
    pending = get_approval(approval_id)
    if not pending:
        return {"type": "error", "message": "Approval session expired or not found."}

    if not approved:
        delete_approval(approval_id)
        return {"type": "rejected", "message": "Action was rejected by user."}

    tool_name = pending["tool_name"]
    tool_args = pending["tool_args"]

    # Execute approved action
    exec_result = dispatch_tool_call(tool_name, tool_args)

    # Preserve approval for retry if Docker daemon/container was transiently unavailable
    err_msg = exec_result.get("error") or ""
    if tool_name == "execute_sandbox_command" and err_msg.startswith(
        ("Docker daemon connection error", "Sandbox container is not running")
    ):
        return {
            "type": "error",
            "retryable": True,
            "approval_id": approval_id,
            "tool_name": tool_name,
            "command": tool_args.get("command", ""),
            "message": err_msg,
        }

    delete_approval(approval_id)

    actual_filename = (
        (exec_result.get("filename") or tool_args.get("filename"))
        if tool_name == "write_workspace_file"
        else None
    )
    renamed_from = exec_result.get("renamed_from") if tool_name == "write_workspace_file" else None

    result: Dict[str, Any] = {
        "type": "executed",
        "tool_name": tool_name,
        "command": tool_args.get("command", "") or actual_filename or "",
        "file_updated": actual_filename,
        "new_content": tool_args.get("content") if tool_name == "write_workspace_file" else None,
        "execution_output": exec_result.get("output", "") or exec_result.get("status", "Done"),
        "exit_code": exec_result.get("exit_code", 0),
        "message": (
            f"Successfully updated `{actual_filename}`."
            if tool_name == "write_workspace_file"
            else f"Executed `{tool_args.get('command')}`."
        ),
    }
    if renamed_from:
        result["renamed_from"] = renamed_from

    if include_followup and needs_post_exec_followup(
        pending.get("user_message", ""), tool_name, exec_result
    ):
        try:
            followup_data = _run_post_exec_followup(pending, exec_result)
            result.update(followup_data)
        except Exception:
            # Never fail an already-completed tool execution if follow-up inference fails
            pass

    return result
