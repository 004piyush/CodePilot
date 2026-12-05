// src/hooks/useSandbox.js
import { useState, useCallback, useRef, useEffect } from "react";
import { authFetch, BACKEND_URL } from "../utils/authHelpers";

export function useSandbox() {
  const [output, setOutput] = useState([
    "$ # CodePilot Docker Sandbox initialized",
    "$ # Ready to compile and run your code.",
  ]);
  const [isRunning, setIsRunning] = useState(false);
  const [sandboxStatus, setSandboxStatus] = useState("checking"); // "checking" | "connected" | "disconnected"

  // Ref lock to block duplicate executions in the same render tick
  const runningRef = useRef(false);

  // Poll FastAPI health endpoint to track Docker status
  const checkStatus = useCallback(async () => {
    try {
      const res = await authFetch(`${BACKEND_URL}/api/health`);
      const data = await res.json();
      setSandboxStatus(data.status === "ok" ? "connected" : "disconnected");
    } catch {
      setSandboxStatus("disconnected");
    }
  }, []);

  useEffect(() => {
    checkStatus();
    const interval = setInterval(checkStatus, 8000);
    return () => clearInterval(interval);
  }, [checkStatus]);

  const appendLines = useCallback((rawText) => {
    if (rawText === undefined || rawText === null) return;
    const splitLines = String(rawText).split("\n");
    setOutput((prev) => [...prev, ...splitLines]);
  }, []);

  const runCode = useCallback(
    async (code, language = "java", filename = null, options = {}) => {
      if (runningRef.current || sandboxStatus !== "connected") return;
      const { autoSaveBeforeRun = true, autoSyncJava = true } = options;
      runningRef.current = true;
      setIsRunning(true);

      appendLines(`$ [Executing ${language.toUpperCase()} in Docker sandbox...]`);

      try {
        const response = await authFetch(`${BACKEND_URL}/api/execute`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            code: autoSaveBeforeRun ? code : null,
            language,
            filename,
            auto_sync_java: autoSyncJava,
          }),
        });

        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        // 1. Log stdout output
        if (data.output) {
          appendLines(data.output);
        }

        // 2. Log stderr or Docker errors if present
        if (data.error && data.error !== data.output) {
          appendLines(data.error);
        }

        // 3. Fallback safely if exit_code is missing
        const exitCode = data.exit_code ?? data.exitCode ?? (data.error ? 1 : 0);
        appendLines(`$ [Process exited with code ${exitCode}]`);
      } catch (err) {
        appendLines(`$ Execution error: ${err.message}`);
      } finally {
        runningRef.current = false;
        setIsRunning(false);
      }
    },
    [appendLines, sandboxStatus]
  );

  return {
    output,
    setOutput,
    isRunning,
    sandboxStatus,
    refreshSandboxStatus: checkStatus,
    runCode,
    appendLog: appendLines, // Exposes appendLog so App.jsx can write agent logs directly
    clearTerminal: () => setOutput([]),
  };
}