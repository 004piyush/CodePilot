import Editor from "@monaco-editor/react";
import { FileCode, FileText } from "lucide-react";

function handleBeforeMount(monaco) {
  if (monaco?.editor?.defineTheme) {
    monaco.editor.defineTheme("linear-dark", {
      base: "vs-dark",
      inherit: true,
      rules: [],
      colors: {
        "editor.background": "#0B0C0E",
        "editorLineNumber.foreground": "#4B5058",
        "editorLineNumber.activeForeground": "#8A8F98",
        "editor.lineHighlightBackground": "#13151A",
        "editorGutter.background": "#0B0C0E",
      },
    });
  }
}

export default function CodeEditor({
  code,
  setCode,
  language = "plaintext",
  fileName = "HelloWorld.java",
  files = null,
  onSelectFile = null,
  fontSize = 13,
  tabSize = 2,
}) {
  const tabs = files && files.length > 0 ? files : [fileName];

  return (
    <div className="flex flex-col h-full min-w-0 bg-[#0B0C0E]">
      {/* Flat, Border-Separated Editor Tab Bar */}
      <div className="h-9 bg-[#08090A] border-b border-white/[0.08] flex items-stretch overflow-x-auto shrink-0 select-none">
        {tabs.map((tabName) => {
          const isActive = tabName === fileName;
          const isCodeFile = [".java", ".py", ".js", ".jsx", ".ts", ".tsx"].some((ext) =>
            tabName.endsWith(ext)
          );
          const Icon = isCodeFile ? FileCode : FileText;

          return (
            <button
              key={tabName}
              type="button"
              onClick={() => onSelectFile && onSelectFile(tabName)}
              className={`inline-flex items-center gap-1.5 px-3.5 h-full border-r border-white/[0.08] text-xs font-mono whitespace-nowrap transition-colors duration-150 cursor-pointer ${
                isActive
                  ? "bg-[#0B0C0E] text-[#F7F8F8] border-b border-b-[#F7F8F8]"
                  : "bg-[#08090A] text-[#62666D] hover:text-[#D0D6E0]"
              }`}
            >
              <Icon className={`w-3.5 h-3.5 ${isActive ? "text-[#D0D6E0]" : "text-[#62666D]"}`} />
              <span>{tabName}</span>
            </button>
          );
        })}
      </div>

      {/* Editor Body */}
      <div className="flex-1 overflow-hidden bg-[#0B0C0E]">
        <Editor
          height="100%"
          language={language}
          theme="linear-dark"
          beforeMount={handleBeforeMount}
          value={code}
          onChange={(val) => setCode(val || "")}
          options={{
            minimap: { enabled: false },
            fontSize,
            tabSize,
            fontFamily: "JetBrains Mono, Fira Code, ui-monospace, monospace",
            lineNumbers: "on",
            scrollBeyondLastLine: false,
            automaticLayout: true,
          }}
        />
      </div>
    </div>
  );
}