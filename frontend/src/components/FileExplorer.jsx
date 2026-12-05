import { useState, useRef, useEffect } from "react";
import { ChevronDown, Folder, FileCode, Plus, FileText, Trash2, Pencil } from "lucide-react";

export default function FileExplorer({
  files = ["HelloWorld.java", "demo.py"],
  activeFile = "HelloWorld.java",
  onSelectFile,
  onCreateFile,
  onDeleteFile,
  onRenameFile,
}) {
  const [isCreating, setIsCreating] = useState(false);
  const [newFileName, setNewFileName] = useState("");
  const [renamingFile, setRenamingFile] = useState(null);
  const [renameValue, setRenameValue] = useState("");
  const inputRef = useRef(null);
  const renameInputRef = useRef(null);

  useEffect(() => {
    if (isCreating && inputRef.current) {
      inputRef.current.focus();
    }
  }, [isCreating]);

  useEffect(() => {
    if (renamingFile && renameInputRef.current) {
      renameInputRef.current.focus();
      renameInputRef.current.select();
    }
  }, [renamingFile]);

  const handleCreateSubmit = (e) => {
    e.preventDefault();
    const trimmed = newFileName.trim();
    if (trimmed) {
      if (onCreateFile) {
        onCreateFile(trimmed);
      }
      setNewFileName("");
      setIsCreating(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Escape") {
      setNewFileName("");
      setIsCreating(false);
    }
  };

  const startRename = (e, fileName) => {
    e.stopPropagation();
    setRenamingFile(fileName);
    setRenameValue(fileName);
  };

  const cancelRename = () => {
    setRenamingFile(null);
    setRenameValue("");
  };

  const submitRename = async () => {
    if (!renamingFile) return;
    const oldName = renamingFile;
    const trimmed = renameValue.trim();
    cancelRename();

    if (!trimmed || trimmed === oldName) {
      return;
    }
    if (onRenameFile) {
      await onRenameFile(oldName, trimmed);
    }
  };

  const handleRenameKeyDown = async (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      await submitRename();
    } else if (e.key === "Escape") {
      e.preventDefault();
      cancelRename();
    }
  };

  const handleDelete = (e, fileName) => {
    e.stopPropagation();
    if (onDeleteFile) {
      onDeleteFile(fileName);
    }
  };

  const getFileIcon = (fileName, isActive) => {
    const isCode = [".java", ".py", ".js", ".jsx", ".ts", ".tsx"].some((ext) =>
      fileName.endsWith(ext)
    );
    const tone = isActive ? "text-[#F7F8F8]" : "text-[#62666D]";
    return isCode ? (
      <FileCode className={`w-3.5 h-3.5 shrink-0 ${tone}`} />
    ) : (
      <FileText className={`w-3.5 h-3.5 shrink-0 ${tone}`} />
    );
  };

  return (
    <div className="h-full w-full min-w-0 bg-[#08090A] border-r border-white/[0.08] flex flex-col select-none overflow-hidden">
      {/* Explorer Header */}
      <div className="h-9 px-3 text-[11px] font-mono text-[#62666D] flex items-center justify-between shrink-0 border-b border-white/[0.08]">
        <span>Explorer</span>
        <button
          type="button"
          onClick={() => setIsCreating(true)}
          title="New File"
          className="p-1 text-[#8A8F98] hover:text-[#F7F8F8] hover:bg-white/[0.06] rounded transition-colors duration-150 cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Directory Tree */}
      <div className="p-2 text-xs space-y-1 font-mono overflow-y-auto">
        <div className="flex items-center gap-1.5 py-1 px-2 rounded text-[#8A8F98]">
          <ChevronDown className="w-3.5 h-3.5 text-[#62666D] shrink-0" />
          <Folder className="w-3.5 h-3.5 text-[#8A8F98] shrink-0" />
          <span className="truncate">workspace</span>
        </div>

        <div className="pl-3 space-y-0.5">
          {files.map((fileName) => {
            const isActive = activeFile === fileName;
            const isRenaming = renamingFile === fileName;
            return (
              <div
                key={fileName}
                onClick={() => {
                  if (!isRenaming && onSelectFile) {
                    onSelectFile(fileName);
                  }
                }}
                onDoubleClick={(e) => startRename(e, fileName)}
                className={`group flex items-center justify-between py-1.5 px-2.5 rounded cursor-pointer transition-colors duration-150 ${
                  isActive
                    ? "bg-white/[0.06] text-[#F7F8F8]"
                    : "text-[#8A8F98] hover:bg-white/[0.04] hover:text-[#D0D6E0]"
                }`}
              >
                <div className="flex items-center gap-2 truncate min-w-0 flex-1">
                  {getFileIcon(fileName, isActive)}
                  {isRenaming ? (
                    <input
                      ref={renameInputRef}
                      type="text"
                      aria-label={`Rename ${fileName}`}
                      value={renameValue}
                      onChange={(e) => setRenameValue(e.target.value)}
                      onKeyDown={handleRenameKeyDown}
                      onBlur={cancelRename}
                      onClick={(e) => e.stopPropagation()}
                      onDoubleClick={(e) => e.stopPropagation()}
                      className="w-full min-w-0 font-mono text-xs bg-[#16181D] border border-white/[0.15] rounded px-1.5 py-0.5 text-[#F7F8F8] focus:outline-none focus:border-white/30"
                    />
                  ) : (
                    <span className="truncate">{fileName}</span>
                  )}
                </div>

                {!isRenaming && (
                  <div className="flex items-center gap-0.5 ml-1 shrink-0">
                    <button
                      type="button"
                      title={`Rename ${fileName}`}
                      aria-label={`Rename ${fileName}`}
                      onClick={(e) => startRename(e, fileName)}
                      className="opacity-0 group-hover:opacity-100 p-0.5 text-[#62666D] hover:text-[#F7F8F8] hover:bg-white/[0.08] rounded transition-colors duration-150 cursor-pointer"
                    >
                      <Pencil className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      title={`Delete ${fileName}`}
                      onClick={(e) => handleDelete(e, fileName)}
                      className="opacity-0 group-hover:opacity-100 p-0.5 text-[#62666D] hover:text-rose-400/90 hover:bg-rose-500/10 rounded transition-colors duration-150 cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                )}
              </div>
            );
          })}

          {isCreating && (
            <form onSubmit={handleCreateSubmit} className="pt-1">
              <input
                ref={inputRef}
                type="text"
                placeholder="filename.ext"
                value={newFileName}
                onChange={(e) => setNewFileName(e.target.value)}
                onKeyDown={handleKeyDown}
                onBlur={() => {
                  if (!newFileName.trim()) {
                    setIsCreating(false);
                  }
                }}
                className="w-full bg-[#16181D] border border-white/[0.12] focus:border-white/30 text-[#F7F8F8] placeholder-[#62666D] px-2.5 py-1 rounded text-xs focus:outline-none font-mono"
              />
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
