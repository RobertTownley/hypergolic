import type { WorkingHoursConfig, WorkingHoursWindow } from "@/api/system";

function secondsOf(clock: string): number {
  const [h = 0, m = 0, s = 0] = clock.split(":").map(Number);
  return h * 3600 + m * 60 + s;
}

function windowContains(window: WorkingHoursWindow, now: Date): boolean {
  const clock = now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds();
  const start = secondsOf(window.start);
  const end = secondsOf(window.end);
  const today = (now.getDay() + 6) % 7;
  const yesterday = (today + 6) % 7;
  if (start < end) return window.days.includes(today) && clock >= start && clock < end;
  return (window.days.includes(today) && clock >= start) || (window.days.includes(yesterday) && clock < end);
}

export function isWithinWorkingHours(config: WorkingHoursConfig | null, now: Date): boolean {
  if (!config) return true;
  return config.windows.some((window) => windowContains(window, now));
}
