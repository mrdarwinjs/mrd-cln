// Same English source strings and catalogs as the Python interface (mrdcln/locales).
let strings: Record<string, string> = {};

export function setCatalog(catalog: Record<string, string>): void {
  strings = catalog;
}

/** t("{n} files", { n: 3 }). Unknown strings stay English. */
export function t(text: string, values?: Record<string, unknown>): string {
  const out = strings[text] ?? text;
  if (!values) return out;
  return out.replace(/\{(\w+)(?::[^}]*)?\}/g, (whole, name) => (name in values ? String(values[name]) : whole));
}

export function size(bytes: number): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let n = bytes;
  let i = 0;
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i++;
  }
  return `${i ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}

export const when = (seconds: number) => new Date(seconds * 1000).toLocaleString();
