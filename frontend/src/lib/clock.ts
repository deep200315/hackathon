export const FIRST_MINUTE = 8 * 60 + 40;
export const LAST_MINUTE = 9 * 60 + 5;
export const DEFAULT_MINUTE = 8 * 60 + 53;

export function formatMinute(minute: number): string {
  const hours = String(Math.floor(minute / 60)).padStart(2, "0");
  const minutes = String(minute % 60).padStart(2, "0");
  return `${hours}:${minutes}`;
}

export function newSessionId(): string {
  return `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
