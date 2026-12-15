export function money(cents: number): string {
  return `¥${(cents / 100).toFixed(2)}`;
}

export function grams(value: number): string {
  if (value >= 1000) return `${(value / 1000).toFixed(2)} kg`;
  return `${Math.round(value)} g`;
}

export function latency(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${value} ms`;
}

export function sourceLabel(source: "llm" | "fallback"): string {
  return source === "llm" ? "LLM" : "兜底";
}

export function shortId(id: string): string {
  return id.length <= 14 ? id : `${id.slice(0, 8)}…${id.slice(-4)}`;
}