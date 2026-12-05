export type BytesLocale = "es" | "en";

const UNITS = ["B", "KB", "MB", "GB"] as const;

export function formatBytes(bytes: number, locale: BytesLocale): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const exponent = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), UNITS.length - 1);
  const value = bytes / 1024 ** exponent;
  const formatter = new Intl.NumberFormat(locale === "es" ? "es-ES" : "en-US", {
    maximumFractionDigits: exponent === 0 || value >= 10 ? 0 : 1,
  });
  return `${formatter.format(value)} ${UNITS[exponent]}`;
}

export function formatPercent(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0";
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: value < 10 ? 1 : 0,
  }).format(value);
}

export function formatConfidence(value: number): string {
  return `${(value * 100).toFixed(2)}%`;
}

export function savingsLabel(template: string, percent: number): string {
  return template.replace("{{percent}}", formatPercent(percent));
}

export function downloadLabel(template: string, name: string): string {
  return template.replace("{{name}}", name);
}
