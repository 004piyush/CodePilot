# backend/agent_parsers.py
import difflib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from agent_prompts import INTENT_CLASSIFIER_PROMPT

FILE_MENTION_PATTERN = re.compile(
    r"(?:[\w.-]+/)*[\w.-]+\.(?:java|py|js|ts|tsx|jsx|txt|json|toml|yaml|yml|md|html|css|sh)\b"
)


def trim_file_context(content: str, max_lines: int = 120, max_chars: int = 3500) -> str:
    """Trims large file content to optimize prompt evaluation latency."""
    if not content:
        return ""
    lines = content.splitlines()
    if len(lines) <= max_lines and len(content) <= max_chars:
        return content

    head = lines[:80]
    tail = lines[-30:]
    trimmed = (
        "\n".join(head)
        + f"\n\n# ... [Trimmed {len(lines) - 110} lines for performance] ...\n\n"
        + "\n".join(tail)
    )
    return trimmed[:max_chars]


def extract_mentioned_files(message: str) -> List[str]:
    """Extracts unique workspace file paths mentioned in user text, preserving order."""
    if not message:
        return []
    seen = set()
    ordered: List[str] = []
    for match in FILE_MENTION_PATTERN.findall(message):
        normalized = match.strip("./")
        if normalized and normalized not in seen:
            seen.add(normalized)
            ordered.append(normalized)
    return ordered


def infer_default_filename(
    message: str,
    active_file: Optional[str],
    code_hint: str = "",
) -> str:
    """Infers a sensible default target file instead of hardcoding one language."""
    if active_file:
        return active_file

    msg_lower = (message or "").lower()
    hint_lower = (code_hint or "").lower()
    if "java" in msg_lower or "public class " in hint_lower:
        return "HelloWorld.java"
    if "javascript" in msg_lower or "node" in msg_lower or "console.log(" in hint_lower:
        return "index.js"
    return "main.py"


def extract_json_tool_call(content: str) -> Optional[Dict[str, Any]]:
    """Extracts a JSON tool call if the local model emits it inside plain text."""
    if not content:
        return None
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    raw = match.group(1) if match else content.strip()

    try:
        data = json.loads(raw)
        if isinstance(data, dict) and "name" in data:
            return data
    except Exception:
        start = content.find("{")
        end = content.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                data = json.loads(content[start : end + 1])
                if isinstance(data, dict) and "name" in data:
                    return data
            except Exception:
                pass
    return None


def extract_clean_code(content_val: Any) -> str:
    """Extracts pure code and decodes literal escaped newlines and quotes."""
    if isinstance(content_val, dict):
        val = (
            content_val.get("content")
            or content_val.get("new_content")
            or content_val.get("code")
            or ""
        )
        return extract_clean_code(val)

    if not isinstance(content_val, str):
        return str(content_val)

    text = content_val.strip()
    from_json_wrapper = False

    # 1. Strip markdown fences if present
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
        else:
            text = "\n".join(lines[1:]).strip()

    # 2. Extract content from JSON schema wrapper if leaked
    if '"name"' in text and ('"content"' in text or '"new_content"' in text):
        marker = re.search(r'["\'](?:new_content|content)["\']\s*:\s*(?:"""|")?', text)
        if marker:
            from_json_wrapper = True
            text = text[marker.end():].strip()
            text = re.sub(r'(?:"""|")?\s*\}\s*\}?\s*$', "", text).strip()

    # 3. Strip standalone triple double quotes
    if text.startswith('"""') and text.endswith('"""'):
        text = text[3:-3].strip()
    elif text.startswith('"""'):
        text = text.lstrip('"').strip()
    if text.endswith('"""'):
        text = text.rstrip('"').strip()

    # 4. Decode escaped newlines/tabs/quotes only when code arrived JSON-string-encoded;
    #    running this on normal multi-line code corrupts string literals like "\n".
    if from_json_wrapper or ("\n" not in text and "\\n" in text):
        if "\\n" in text:
            text = text.replace("\\r\\n", "\n").replace("\\n", "\n")
        if "\\t" in text:
            text = text.replace("\\t", "    ")
        if '\\"' in text:
            text = text.replace('\\"', '"')

    return text.strip()


def _has_strong_action_signal(message: str, active_file: Optional[str]) -> bool:
    """Detects unambiguous coding/workspace intent to prevent 1.5B CHAT misrouting."""
    if extract_mentioned_files(message):
        return True
    msg_lower = (message or "").lower().strip()
    if not msg_lower:
        return False
    strong_verbs = (
        "write ",
        "edit ",
        "update ",
        "modify ",
        "fix ",
        "debug ",
        "run ",
        "execute ",
        "compile ",
        "refactor ",
        "implement ",
        "create ",
        "list files",
        "show files",
        "what files",
    )
    if any(verb in msg_lower for verb in strong_verbs):
        return True
    if active_file and any(
        phrase in msg_lower
        for phrase in ("this file", "the file", "current file", "run it", "explain it", "fix it")
    ):
        return True
    return False


def classify_intent(
    message: str,
    client: Any,
    model_name: str,
    history: Optional[List[Dict[str, str]]] = None,
    active_file: Optional[str] = None,
) -> str:
    """Classifies user intent dynamically into ACTION or CHAT with optional turn context."""
    context_lines: List[str] = []
    if active_file:
        context_lines.append(f"[Active file: {active_file}]")
    if history:
        recent = [m for m in history if (m.get("content") or "").strip()][-2:]
        for item in recent:
            role = item.get("role", "user")
            snippet = (item.get("content") or "").strip().replace("\n", " ")[:160]
            context_lines.append(f"[Previous {role}: {snippet}]")

    classifier_input = (
        "\n".join(context_lines) + f"\nCurrent message: {message}"
        if context_lines
        else message
    )
    classification_prompt = [
        {"role": "system", "content": INTENT_CLASSIFIER_PROMPT},
        {"role": "user", "content": classifier_input},
    ]

    try:
        res = client.chat.completions.create(
            model=model_name,
            messages=classification_prompt,
            temperature=0.0,
            max_tokens=5,
            extra_body={"keep_alive": "30m"},
        )
        decision = (res.choices[0].message.content or "").strip().upper()
        if "ACTION" in decision:
            return "ACTION"
        return "ACTION" if _has_strong_action_signal(message, active_file) else "CHAT"
    except Exception:
        return "ACTION"


def _java_compile_and_run_cmd(target_java: str) -> str:
    path = Path(target_java)
    class_name = path.stem
    parent = path.parent.as_posix()
    if parent and parent != ".":
        return f"javac {target_java} && java -cp {parent} {class_name}"
    return f"javac {target_java} && java {class_name}"


def _command_for_target_file(target_file: str, stripped: str, cmd_lower: str) -> str:
    """Applies runtime-specific execution guards for a resolved target file."""
    if target_file.endswith(".py"):
        valid_py_cmd = any(
            cmd_lower.startswith(prefix)
            for prefix in ("python3 ", "python ", "pytest ", "python3 -m ", "python -m ")
        )
        if valid_py_cmd and target_file.lower() in cmd_lower:
            return stripped
        return f"python3 {target_file}"

    if target_file.endswith(".java"):
        if "javac " in cmd_lower and "&&" in cmd_lower and "java " in cmd_lower:
            return stripped
        return _java_compile_and_run_cmd(target_file)

    if target_file.endswith(".js"):
        valid_js_cmd = any(cmd_lower.startswith(prefix) for prefix in ("node ", "npm ", "npx "))
        if valid_js_cmd and target_file.lower() in cmd_lower:
            return stripped
        return f"node {target_file}"

    return stripped


def guard_sandbox_command(
    cmd: str,
    msg_lower: str,
    mentioned_files: List[str],
    active_file: Optional[str] = None,
) -> str:
    """
    Prevents language hallucination while preserving legitimate CLI flags and test runners.
    """
    stripped = (cmd or "").strip()
    cmd_lower = stripped.lower()

    # Python execution guard
    py_mentioned = [f for f in mentioned_files if f.endswith(".py")]
    if py_mentioned or "main.py" in msg_lower or ".py" in msg_lower or "python" in msg_lower:
        target_py = py_mentioned[0] if py_mentioned else (
            active_file if active_file and active_file.endswith(".py") else "main.py"
        )
        return _command_for_target_file(target_py, stripped, cmd_lower)

    # Java execution guard (check "javascript" separately so "java" never substring-matches it)
    java_mentioned = [f for f in mentioned_files if f.endswith(".java")]
    asks_java = bool(re.search(r"\bjava\b", msg_lower)) and "javascript" not in msg_lower
    if java_mentioned or "helloworld.java" in msg_lower or ".java" in msg_lower or asks_java:
        target_java = java_mentioned[0] if java_mentioned else (
            active_file if active_file and active_file.endswith(".java") else "HelloWorld.java"
        )
        return _command_for_target_file(target_java, stripped, cmd_lower)

    # JavaScript / Node.js execution guard
    js_mentioned = [f for f in mentioned_files if f.endswith(".js")]
    if (
        js_mentioned
        or "index.js" in msg_lower
        or ".js" in msg_lower
        or "javascript" in msg_lower
        or re.search(r"\bnode\b", msg_lower)
    ):
        target_js = js_mentioned[0] if js_mentioned else (
            active_file if active_file and active_file.endswith(".js") else "index.js"
        )
        return _command_for_target_file(target_js, stripped, cmd_lower)

    # Active-file fallback when user says "run it" / "execute" without naming a language
    if active_file and active_file.endswith((".py", ".java", ".js")) and not mentioned_files:
        inspection_cmds = ("ls", "pwd", "cat ", "head ", "tail ", "find ", "grep ", "which ")
        if not stripped or (
            not cmd_lower.startswith(inspection_cmds)
            and any(rt in cmd_lower for rt in ("python", "javac", "java ", "node "))
        ):
            return _command_for_target_file(active_file, stripped, cmd_lower)

    return stripped


def needs_post_exec_followup(
    user_message: str,
    tool_name: str,
    exec_result: Dict[str, Any],
) -> bool:
    """
    Determines whether approved tool execution should continue into an AI summary/fix step.
    Simple successful runs return immediately without extra LLM latency.
    """
    msg_lower = (user_message or "").lower()

    if tool_name == "execute_sandbox_command":
        if exec_result.get("exit_code", 0) != 0:
            return True
        explain_triggers = ["explain", "analyze", "debug", "why", "fix", "what happened"]
        return any(trigger in msg_lower for trigger in explain_triggers)

    if tool_name == "write_workspace_file":
        chained_run_triggers = [
            "and run",
            "and execute",
            "and test",
            "then run",
            "then execute",
            "then test",
        ]
        return any(trigger in msg_lower for trigger in chained_run_triggers)

    return False


def generate_unified_diff(filename: str, old_content: str, new_content: str) -> str:
    """Generates a unified diff string between existing and proposed file contents."""
    old_lines = (old_content or "").splitlines(keepends=True)
    new_lines = (new_content or "").splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
            lineterm="",
        )
    )
    return "\n".join(diff_lines)
