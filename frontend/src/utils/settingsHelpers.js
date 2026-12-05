export const SETTINGS_STORAGE_KEY = "codepilot_settings_v1";

export const DEFAULT_SETTINGS = {
  model: "qwen2.5-coder:1.5b",
  temperature: 0.1,
  requireFileApproval: true,
  requireShellApproval: true,
  autoSyncJava: true,
  fontSize: 13,
  tabSize: 2,
  autoSaveBeforeRun: true,
};

export function loadSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_SETTINGS };
    const parsed = JSON.parse(raw);
    return {
      ...DEFAULT_SETTINGS,
      ...parsed,
      temperature:
        typeof parsed.temperature === "number"
          ? Math.max(0, Math.min(0.8, parsed.temperature))
          : DEFAULT_SETTINGS.temperature,
      fontSize: [12, 13, 14, 15].includes(Number(parsed.fontSize))
        ? Number(parsed.fontSize)
        : DEFAULT_SETTINGS.fontSize,
      tabSize: [2, 4].includes(Number(parsed.tabSize))
        ? Number(parsed.tabSize)
        : DEFAULT_SETTINGS.tabSize,
    };
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

export function saveSettings(nextSettings) {
  try {
    localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(nextSettings));
  } catch (e) {
    console.warn("Failed to persist settings to localStorage", e);
  }
}
