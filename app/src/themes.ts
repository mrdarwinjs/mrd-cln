// The same seven themes as the Python interface (THEMES in mrdcln/gui.py; tests keep them equal).
export type Theme = Record<"bg" | "side" | "card" | "card2" | "text" | "subtext" | "border" | "accent" | "accent_text" | "warn" | "good", string> & { mode: string };

export const THEMES: Record<string, Theme> = {
  "Dark": { bg: "#0b0e14", side: "#11151d", card: "#161b24", card2: "#1e2430", text: "#e6edf3", subtext: "#9aa7b4", border: "#2b3340", accent: "#7c5cff", accent_text: "#b9a8ff", warn: "#f0b429", good: "#3fb950", mode: "dark" },
  "Light": { bg: "#eef1f6", side: "#ffffff", card: "#ffffff", card2: "#f3f5f9", text: "#1f2328", subtext: "#57606a", border: "#d6dbe3", accent: "#0969da", accent_text: "#0969da", warn: "#9a6700", good: "#1a7f37", mode: "light" },
  "GitHub Dark": { bg: "#0d1117", side: "#010409", card: "#161b22", card2: "#21262d", text: "#e6edf3", subtext: "#8b949e", border: "#30363d", accent: "#1f6feb", accent_text: "#58a6ff", warn: "#d29922", good: "#3fb950", mode: "dark" },
  "GitHub Light": { bg: "#f6f8fa", side: "#ffffff", card: "#ffffff", card2: "#f6f8fa", text: "#1f2328", subtext: "#59636e", border: "#d1d9e0", accent: "#0969da", accent_text: "#0969da", warn: "#9a6700", good: "#1a7f37", mode: "light" },
  "Purple": { bg: "#0e0a14", side: "#160f1f", card: "#1b1326", card2: "#251a33", text: "#efe7fa", subtext: "#b3a3c7", border: "#3a2a50", accent: "#a855f7", accent_text: "#d8b4fe", warn: "#f5c451", good: "#4ade80", mode: "dark" },
  "Cyber": { bg: "#050806", side: "#0a100c", card: "#0d1510", card2: "#132019", text: "#c8ffd6", subtext: "#7fc796", border: "#1d3a26", accent: "#00c853", accent_text: "#4dff88", warn: "#ffd54f", good: "#4dff88", mode: "dark" },
  "Ocean": { bg: "#060b14", side: "#0b1322", card: "#0f192b", card2: "#15223a", text: "#dbe9ff", subtext: "#8fb0d9", border: "#1f3557", accent: "#2f81f7", accent_text: "#79b8ff", warn: "#e3b341", good: "#56d364", mode: "dark" },
};

export function applyTheme(name: string): void {
  const theme = THEMES[name] ?? THEMES.Dark;
  const style = document.documentElement.style;
  for (const [key, value] of Object.entries(theme)) {
    if (key !== "mode") style.setProperty(`--${key.replace("_", "-")}`, value);
  }
  style.colorScheme = theme.mode;
}

/** applyTheme with a color cross-fade, for a theme picked by the user. */
export function fadeTheme(name: string): void {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return applyTheme(name);
  // A skipped transition (second quick click, hidden window) still applies the theme.
  document.startViewTransition(() => applyTheme(name)).ready.catch(() => {});
}
