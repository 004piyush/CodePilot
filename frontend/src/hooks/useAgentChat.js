// src/hooks/useAgentChat.js
import { useState, useCallback } from "react";
import { authFetch, BACKEND_URL } from "../utils/authHelpers";

export function useAgentChat(onCommandApproved, onFileUpdated, agentSettings = {}) {
  const {
    model = "qwen2.5-coder:1.5b",
    temperature = 0.1,
    requireFileApproval = true,
    requireShellApproval = true,
    autoSyncJava = true,
  } = agentSettings || {};
  const [messages, setMessages] = useState([
    {
      id: "init-1",
      sender: "assistant",
      role: "assistant",
      text: "Hello! I'm CodePilot AI. I can inspect your code, edit files, or run sandbox commands inside Docker.",
      content: "Hello! I'm CodePilot AI. I can inspect your code, edit files, or run sandbox commands inside Docker.",
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    },
  ]);

  const [pendingApproval, setPendingApproval] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  const executeApproval = useCallback(
    async (approvalId, command, toolName) => {
      let currentApprovalId = approvalId;
      let currentCommand = command;
      let currentToolName = toolName;

      // Support at most one chained follow-up auto-approval (e.g., write then run) safely
      for (let step = 0; step < 2; step += 1) {
        const res = await authFetch(`${BACKEND_URL}/api/chat/approve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            approval_id: currentApprovalId,
            approved: true,
          }),
        });

        if (!res.ok) {
          throw new Error(`Server returned ${res.status}`);
        }

        const data = await res.json();

        if (data.type === "error") {
          if (data.retryable) {
            setPendingApproval({
              approvalId: data.approval_id || currentApprovalId,
              command: data.command || currentCommand,
              toolName: data.tool_name || currentToolName,
              diff: null,
              status: "pending",
            });
          }
          setMessages((prev) => [
            ...prev,
            {
              id: `err-${Date.now()}-${step}`,
              sender: "assistant",
              role: "assistant",
              text: data.message || "Error executing approved action.",
              content: data.message || "Error executing approved action.",
              time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            },
          ]);
          return;
        }

        // Sync updated (and potentially auto-renamed) workspace code to the editor
        if (data.file_updated && data.new_content !== undefined && data.new_content !== null && onFileUpdated) {
          onFileUpdated(data.file_updated, data.new_content, data.renamed_from || null);
        }

        // Forward executed command to terminal
        if (onCommandApproved && (currentToolName === "execute_sandbox_command" || currentCommand)) {
          onCommandApproved(currentCommand, data.execution_output);
        }

        const actionSummary =
          currentToolName === "write_workspace_file"
            ? `File '${data.file_updated || currentCommand}' updated.`
            : `Command executed: ${currentCommand}`;

        const nextMessages = [
          {
            id: `assistant-${Date.now()}-${step}`,
            sender: "assistant",
            role: "assistant",
            text: data.message || actionSummary,
            content: data.message || actionSummary,
            time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          },
        ];

        if (data.assistant_summary) {
          nextMessages.push({
            id: `assistant-summary-${Date.now()}-${step}`,
            sender: "assistant",
            role: "assistant",
            text: data.assistant_summary,
            content: data.assistant_summary,
            time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          });
        }

        const followUp = data.follow_up;
        if (followUp && followUp.type === "tool_approval_request") {
          const autoApproveFollowUp =
            (followUp.tool_name === "write_workspace_file" && !requireFileApproval) ||
            (followUp.tool_name === "execute_sandbox_command" && !requireShellApproval);

          if (autoApproveFollowUp && step === 0) {
            setMessages((prev) => [...prev, ...nextMessages]);
            currentApprovalId = followUp.approval_id;
            currentCommand = followUp.command;
            currentToolName = followUp.tool_name;
            continue;
          }

          setPendingApproval({
            approvalId: followUp.approval_id,
            command: followUp.command,
            toolName: followUp.tool_name,
            diff: followUp.diff ?? null,
            status: "pending",
          });

          if (followUp.message) {
            nextMessages.push({
              id: `assistant-followup-${Date.now()}-${step}`,
              sender: "assistant",
              role: "assistant",
              text: followUp.message,
              content: followUp.message,
              time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            });
          }
        }

        setMessages((prev) => [...prev, ...nextMessages]);
        return;
      }
    },
    [onCommandApproved, onFileUpdated, requireFileApproval, requireShellApproval]
  );

  // Send message to /api/chat
  const sendMessage = useCallback(
    async (text, activeFile = null) => {
      if (!text || !text.trim() || isLoading) return;

      const time = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      const userMsg = {
        id: `user-${Date.now()}`,
        sender: "user",
        role: "user",
        text,
        content: text,
        time,
      };

      setMessages((prev) => [...prev, userMsg]);
      setIsLoading(true);

      try {
        // Filter out approval requests and status logs from history payload sent to the LLM
        const historyPayload = messages
          .filter((m) => {
            const raw = m.content || m.text || "";
            if (raw.includes("Approval needed to execute")) return false;
            if (raw.includes("rejected by user") || raw.includes("Action was cancelled")) return false;
            if (raw.includes("Successfully updated")) return false;
            if (raw.includes("Executed `")) return false;
            return true;
          })
          .slice(-10)
          .map((m) => ({
            role: m.role || m.sender,
            content: m.content || m.text,
          }));

        const res = await authFetch(`${BACKEND_URL}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: text,
            history: historyPayload,
            active_file: activeFile,
            model,
            temperature,
            auto_sync_java: autoSyncJava,
          }),
        });

        if (!res.ok) {
          throw new Error(`Server returned ${res.status}`);
        }

        const data = await res.json();

        if (!data || typeof data !== "object") {
          throw new Error("Invalid response received from agent server");
        }

        // 1. Sensitive tool requested: honor client auto-approval toggle or pause for HITL card
        if (data.type === "tool_approval_request") {
          const autoApprove =
            (data.tool_name === "write_workspace_file" && !requireFileApproval) ||
            (data.tool_name === "execute_sandbox_command" && !requireShellApproval);

          if (autoApprove) {
            await executeApproval(data.approval_id, data.command, data.tool_name);
            return;
          }

          setPendingApproval({
            approvalId: data.approval_id,
            command: data.command,
            toolName: data.tool_name,
            diff: data.diff ?? null,
            status: "pending",
          });

          if (data.message) {
            setMessages((prev) => [
              ...prev,
              {
                id: `assistant-${Date.now()}`,
                sender: "assistant",
                role: "assistant",
                text: data.message,
                content: data.message,
                time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
              },
            ]);
          }
        } 
        // 2. Standard assistant message reply
        else if (data.type === "message") {
          setPendingApproval(null);
          setMessages((prev) => [
            ...prev,
            {
              id: `assistant-${Date.now()}`,
              sender: "assistant",
              role: "assistant",
              text: data.content,
              content: data.content,
              time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            },
          ]);
        }
      } catch (err) {
        setMessages((prev) => [
          ...prev,
          {
            id: `err-${Date.now()}`,
            sender: "assistant",
            role: "assistant",
            text: `Agent server offline: ${err.message}`,
            content: `Agent server offline: ${err.message}`,
            time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
          },
        ]);
      } finally {
        setIsLoading(false);
      }
    },
    [
      messages,
      isLoading,
      model,
      temperature,
      requireFileApproval,
      requireShellApproval,
      autoSyncJava,
      executeApproval,
    ]
  );

  // Triggered when user clicks "Approve"
  const approveTool = useCallback(async () => {
    if (!pendingApproval) return;
    const { approvalId, command, toolName } = pendingApproval;

    // Reset pending approval immediately to prevent state collisions
    setPendingApproval(null);
    setIsLoading(true);

    try {
      await executeApproval(approvalId, command, toolName);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          sender: "assistant",
          role: "assistant",
          text: `Error executing approved action: ${err.message}`,
          content: `Error executing approved action: ${err.message}`,
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  }, [pendingApproval, executeApproval]);

  // Triggered when user clicks "Reject"
  const rejectTool = useCallback(async () => {
    if (!pendingApproval) return;
    const { approvalId } = pendingApproval;

    // Reset pending approval immediately
    setPendingApproval(null);
    setIsLoading(true);

    try {
      const res = await authFetch(`${BACKEND_URL}/api/chat/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          approval_id: approvalId,
          approved: false,
        }),
      });

      if (!res.ok) {
        throw new Error(`Server returned ${res.status}`);
      }

      const data = await res.json();

      setMessages((prev) => [
        ...prev,
        {
          id: `assistant-${Date.now()}`,
          sender: "assistant",
          role: "assistant",
          text: data.message || "Action was cancelled.",
          content: data.message || "Action was cancelled.",
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          sender: "assistant",
          role: "assistant",
          text: `Error rejecting tool: ${err.message}`,
          content: `Error rejecting tool: ${err.message}`,
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  }, [pendingApproval]);

  return {
    messages,
    pendingApproval,
    isLoading,
    sendMessage,
    approveTool,
    rejectTool,
  };
}