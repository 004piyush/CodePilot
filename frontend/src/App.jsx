import { useState, useEffect, useRef } from "react";
import { 
  Panel, 
  Group as PanelGroup, 
  Separator as PanelResizeHandle 
} from "react-resizable-panels";

import Header from "./components/Header";
import FileExplorer from "./components/FileExplorer";
import CodeEditor from "./components/CodeEditor";
import Terminal from "./components/Terminal";
import ChatPanel from "./components/chat/ChatPanel";
import LandingLogin from "./components/LandingLogin";
import AuthPage from "./components/AuthPage";
import SettingsModal from "./components/SettingsModal";

import { useSandbox } from "./hooks/useSandbox";
import { useAgentChat } from "./hooks/useAgentChat";
import { BOILERPLATES, getFileInfo } from "./config/templates";
import {
  authFetch,
  clearAuthSession,
  getStoredSession,
  saveAuthSession,
  UNAUTHORIZED_EVENT,
} from "./utils/authHelpers";
import { loadSettings, saveSettings } from "./utils/settingsHelpers";

const STORAGE_KEY = "codepilot_saved_files_v2";

function IdeWorkspace({ session, onSignOut }) {
  const [activeFile, setActiveFile] = useState("HelloWorld.java");
  const [language, setLanguage] = useState("java");
  const [settings, setSettings] = useState(() => loadSettings());
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);

  const handleSaveSettings = (nextSettings) => {
    setSettings(nextSettings);
    saveSettings(nextSettings);
  };

  useEffect(() => {
    const handleSettingsShortcut = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === ",") {
        e.preventDefault();
        setIsSettingsOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleSettingsShortcut);
    return () => window.removeEventListener("keydown", handleSettingsShortcut);
  }, []);

  // 1. Initialize per-file code cache from localStorage; fallback to default boilerplates
  const [codeFiles, setCodeFiles] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) return JSON.parse(saved);
    } catch {
      // Ignore parse errors and use initial state
    }
    return {
      "HelloWorld.java": BOILERPLATES.java.code,
      "main.py": BOILERPLATES.python.code,
      "index.js": BOILERPLATES.javascript.code,
      "server.py": "# Python backend service\n",
      "pyproject.toml": "[project]\nname = \"codepilot\"\nversion = \"0.1.0\"\n",
      "notes.txt": "CodePilot notes and tasks...\n",
    };
  });

  const saveTimeoutRef = useRef(null);
  const activeFileRef = useRef(activeFile);

  useEffect(() => {
    activeFileRef.current = activeFile;
  }, [activeFile]);

  // Terminal logging & sandbox execution hook
  const sandbox = useSandbox();
  const {
    output,
    isRunning,
    sandboxStatus,
    refreshSandboxStatus,
    runCode,
    clearTerminal,
  } = sandbox;

  // Safe logger: dynamically finds the correct appender from useSandbox
  const safeAppendLog = (text) => {
    if (typeof sandbox.appendLog === "function") {
      sandbox.appendLog(text);
    } else if (typeof sandbox.setOutput === "function") {
      sandbox.setOutput((prev) => (Array.isArray(prev) ? [...prev, text] : `${prev}\n${text}`));
    }
  };

  const handleCommandApproved = (command, output) => {
    if (command) {
      safeAppendLog(`$ ${command}`);
      if (output) safeAppendLog(output);
    }
  };

  const syncRenamedFile = (oldName, newName, overrideContent = null) => {
    if (!oldName || !newName || oldName === newName) return;

    setCodeFiles((prev) => {
      const next = {};
      let replaced = false;
      for (const [k, v] of Object.entries(prev)) {
        if (k === oldName) {
          next[newName] = overrideContent !== null ? overrideContent : v;
          replaced = true;
        } else {
          next[k] = v;
        }
      }
      if (!replaced) {
        next[newName] = overrideContent !== null ? overrideContent : (prev[newName] ?? "");
      }
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch (e) {
        console.warn("Failed to write to localStorage", e);
      }
      return next;
    });

    if (activeFileRef.current === oldName) {
      setActiveFile(newName);
      setLanguage(getFileInfo(newName).language);
    }
  };

  const handleFileUpdated = (updatedFilename, newContent, renamedFrom = null) => {
    if (renamedFrom && renamedFrom !== updatedFilename) {
      syncRenamedFile(renamedFrom, updatedFilename, newContent);
      return;
    }

    setCodeFiles((prev) => {
      const next = { ...prev, [updatedFilename]: newContent };
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch (e) {
        console.warn("Failed to write to localStorage", e);
      }
      return next;
    });
  };

  // Agent chat, message timeline & approval gate hook
  const {
    messages,
    pendingApproval,
    isLoading,
    sendMessage,
    approveTool,
    rejectTool,
  } = useAgentChat(handleCommandApproved, handleFileUpdated, settings);

  // Debounced auto-save directly to backend disk (/workspace)
  const persistToBackend = (filename, content) => {
    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current);
    }

    saveTimeoutRef.current = setTimeout(async () => {
      try {
        const res = await authFetch("/api/workspace/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            filename,
            content,
            auto_sync_java: settings.autoSyncJava,
          }),
        });
        if (res.ok) {
          const data = await res.json();
          if (data?.renamed_from && data?.filename && data.filename !== data.renamed_from) {
            syncRenamedFile(data.renamed_from, data.filename);
          }
        }
      } catch {
        // Silently fails if backend is offline; localStorage keeps data safe
      }
    }, 1000);
  };

  // 2. File Selection Handler: preserves edits or loads boilerplate based on extension
  const handleSelectFile = (fileName) => {
    setActiveFile(fileName);
    const { language: detectedLang, defaultCode } = getFileInfo(fileName);
    setLanguage(detectedLang);

    if (codeFiles[fileName] === undefined) {
      setCodeFiles((prev) => {
        const next = { ...prev, [fileName]: defaultCode };
        try {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
        } catch (e) {
          console.warn("Failed to write to localStorage", e);
        }
        return next;
      });
    }
  };

  // 3. New File Creation Handler
  const handleCreateFile = (newFileName) => {
    if (codeFiles[newFileName] !== undefined) {
      handleSelectFile(newFileName);
      return;
    }

    const { language: detectedLang, defaultCode } = getFileInfo(newFileName);

    const updatedFiles = {
      ...codeFiles,
      [newFileName]: defaultCode,
    };

    setCodeFiles(updatedFiles);
    setActiveFile(newFileName);
    setLanguage(detectedLang);

    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(updatedFiles));
    } catch (e) {
      console.warn("Failed to write to localStorage", e);
    }

    persistToBackend(newFileName, defaultCode);
  };

  // 4. Update editor code on change
  const handleCodeChange = (newCode) => {
    const updated = {
      ...codeFiles,
      [activeFile]: newCode,
    };

    setCodeFiles(updated);

    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
    } catch (e) {
      console.warn("Failed to write to localStorage", e);
    }

    persistToBackend(activeFile, newCode);
  };

  // Current editor code based on active file
  const currentCode = codeFiles[activeFile] ?? getFileInfo(activeFile).defaultCode;

  // 5. Immediate manual save shortcut (Ctrl+S / Cmd+S)
  useEffect(() => {
    const handleKeyDown = async (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
        e.preventDefault();
        if (saveTimeoutRef.current) {
          clearTimeout(saveTimeoutRef.current);
        }
        try {
          const res = await authFetch("/api/workspace/save", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              filename: activeFile,
              content: currentCode,
              auto_sync_java: settings.autoSyncJava,
            }),
          });
          if (res.ok) {
            const data = await res.json();
            if (data?.renamed_from && data?.filename && data.filename !== data.renamed_from) {
              syncRenamedFile(data.renamed_from, data.filename);
            }
          }
        } catch {
          // Ignore network errors if backend is offline
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeFile, currentCode, settings.autoSyncJava]);

  useEffect(() => {
    return () => {
      if (saveTimeoutRef.current) clearTimeout(saveTimeoutRef.current);
    };
  }, []);

  const handleRenameFile = async (oldName, newName) => {
    const trimmedNew = (newName || "").trim();
    if (!trimmedNew || trimmedNew === oldName) return;

    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current);
    }

    try {
      let res = await authFetch("/api/files/rename", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_filename: oldName, new_filename: trimmedNew }),
      });

      // Ensure localStorage-seeded files exist on disk before renaming
      if (res.status === 404 && codeFiles[oldName] !== undefined) {
        await authFetch("/api/workspace/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: oldName, content: codeFiles[oldName] }),
        });
        res = await authFetch("/api/files/rename", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ old_filename: oldName, new_filename: trimmedNew }),
        });
      }

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        safeAppendLog(`$ Rename error: ${errData.detail || `HTTP ${res.status}`}`);
        return;
      }

      const data = await res.json();
      syncRenamedFile(oldName, data.new_filename || trimmedNew);
    } catch (err) {
      safeAppendLog(`$ Rename error: ${err.message}`);
    }
  };

  const handleDeleteFile = (fileName) => {
    const remainingFiles = Object.keys(codeFiles).filter((f) => f !== fileName);
    if (remainingFiles.length === 0) return;

    const updatedFiles = { ...codeFiles };
    delete updatedFiles[fileName];

    setCodeFiles(updatedFiles);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(updatedFiles));

    if (activeFile === fileName) {
      const nextFile = remainingFiles[0];
      setActiveFile(nextFile);
      setLanguage(getFileInfo(nextFile).language);
    }
  };

  return (
    <div className="flex flex-col h-screen w-screen bg-[#08090A] text-[#F7F8F8] overflow-hidden font-sans">
      <Header
        sandboxStatus={sandboxStatus}
        session={session}
        onSignOut={onSignOut}
        activeFile={activeFile}
        activeModel={settings.model}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      <div className="flex-1 w-full h-[calc(100vh-2.5rem)] overflow-hidden">
        <PanelGroup id="main-horizontal-group" orientation="horizontal">
          
          {/* Pane 1: File Explorer */}
          <Panel 
            id="panel-explorer"
            defaultSize={20} 
            minSize={50} 
            maxSize={200}
            collapsible={false}
          >
            <FileExplorer
              files={Object.keys(codeFiles)}
              activeFile={activeFile}
              onSelectFile={handleSelectFile}
              onCreateFile={handleCreateFile}
              onDeleteFile={handleDeleteFile}
              onRenameFile={handleRenameFile}
            />
          </Panel>

          <PanelResizeHandle className="w-px bg-white/[0.08] hover:bg-white/[0.25] transition-colors cursor-col-resize active:bg-white/[0.35] select-none" />

          {/* Pane 2: Editor (Top) & Terminal (Bottom) */}
          <Panel id="panel-center" defaultSize={54} minSize={35}>
            <PanelGroup id="center-vertical-group" orientation="vertical">
              <Panel id="panel-editor" defaultSize={65} minSize={30}>
                <CodeEditor
                  code={currentCode}
                  setCode={handleCodeChange}
                  language={language}
                  fileName={activeFile}
                  files={Object.keys(codeFiles)}
                  onSelectFile={handleSelectFile}
                  fontSize={settings.fontSize}
                  tabSize={settings.tabSize}
                />
              </Panel>

              <PanelResizeHandle className="h-px bg-white/[0.08] hover:bg-white/[0.25] transition-colors cursor-row-resize active:bg-white/[0.35] select-none" />

              <Panel id="panel-terminal" defaultSize={35} minSize={15}>
                <Terminal 
                  output={output} 
                  isRunning={isRunning} 
                  sandboxStatus={sandboxStatus}
                  onRunCode={() => {
                    if (saveTimeoutRef.current) {
                      clearTimeout(saveTimeoutRef.current);
                    }
                    runCode(currentCode, language, activeFile, {
                      autoSaveBeforeRun: settings.autoSaveBeforeRun,
                      autoSyncJava: settings.autoSyncJava,
                    });
                  }} 
                  onClearTerminal={clearTerminal}
                />
              </Panel>
            </PanelGroup>
          </Panel>

          <PanelResizeHandle className="w-px bg-white/[0.08] hover:bg-white/[0.25] transition-colors cursor-col-resize active:bg-white/[0.35] select-none" />

          {/* Pane 3: AI Agent Chat */}
          <Panel 
            id="panel-chat"
            defaultSize={28} 
            minSize={40} 
            maxSize={300}
            collapsible={false}
            style={{ minWidth: "300px" }}
            className="min-w-75 flex flex-col h-full"
          >
            <ChatPanel
              messages={messages}
              pendingApproval={pendingApproval}
              isLoading={isLoading}
              onApproveTool={approveTool}
              onRejectTool={rejectTool}
              onSendMessage={(text) => sendMessage(text, activeFile)}
            />
          </Panel>
        </PanelGroup>
      </div>

      <SettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
        settings={settings}
        onSaveSettings={handleSaveSettings}
        sandboxStatus={sandboxStatus}
        session={session}
        onSignOut={onSignOut}
        onSandboxReset={refreshSandboxStatus}
      />
    </div>
  );
}

function parseAuthHash() {
  if (window.location.hash === "#/signup") return "signup";
  if (window.location.hash === "#/login") return "login";
  return "landing";
}

export default function App() {
  const [session, setSession] = useState(() => getStoredSession());
  const [authView, setAuthView] = useState(() => parseAuthHash());

  useEffect(() => {
    const handleHashChange = () => {
      setAuthView(parseAuthHash());
    };
    const handleUnauthorized = () => {
      clearAuthSession();
      setSession(null);
      setAuthView("login");
      window.location.hash = "#/login";
    };
    window.addEventListener("hashchange", handleHashChange);
    window.addEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => {
      window.removeEventListener("hashchange", handleHashChange);
      window.removeEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
    };
  }, []);

  const navigateAuth = (nextView) => {
    setAuthView(nextView);
    const targetHash =
      nextView === "signup" ? "#/signup" : nextView === "login" ? "#/login" : "#/";
    if (window.location.hash !== targetHash) {
      window.location.hash = targetHash;
    }
  };

  const handleAuthenticate = (nextSession) => {
    if (!nextSession?.token) return;
    saveAuthSession(nextSession);
    setSession(nextSession);
    setAuthView("landing");
    if (window.location.hash) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  };

  const handleSignOut = () => {
    clearAuthSession();
    setSession(null);
    navigateAuth("landing");
  };

  if (!session || !session.token) {
    if (authView === "login" || authView === "signup") {
      return (
        <AuthPage
          mode={authView}
          onSwitchMode={(nextMode) => navigateAuth(nextMode)}
          onBack={() => navigateAuth("landing")}
          onAuthenticate={handleAuthenticate}
        />
      );
    }
    return <LandingLogin onOpenWorkspace={() => navigateAuth("login")} />;
  }

  return <IdeWorkspace session={session} onSignOut={handleSignOut} />;
}