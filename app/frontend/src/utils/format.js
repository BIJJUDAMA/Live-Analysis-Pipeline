export function toTime(tsSeconds) {
  if (!tsSeconds) return "--:--";
  return new Date(tsSeconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function toLocalTime(tsMs) {
  if (!tsMs) return "--:--:--";
  return new Date(tsMs).toLocaleTimeString();
}
