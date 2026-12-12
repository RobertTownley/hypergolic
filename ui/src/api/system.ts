import { getJson, jsonBody } from "@/api/http";
import type { Effort } from "@/shared/types/session";

const BASE = "/api";

export interface WorkingHoursWindow {
  start: string;
  end: string;
  days: number[];
}

export interface WorkingHoursConfig {
  windows: WorkingHoursWindow[];
  message: string;
}

export interface Pricing {
  input: number;
  output: number;
  cache_write: number;
  cache_read: number;
}

export interface ModelInfo {
  key: string;
  label: string;
  provider: string;
  pricing: Pricing;
  is_default: boolean;
  default_effort?: Effort | null;
  supported_efforts?: Effort[];
}

export interface SystemConfig {
  models: ModelInfo[];
  default_role: string;
  default_project: string | null;
  truncate_token_threshold: number;
  working_hours: WorkingHoursConfig | null;
}

export async function fetchSystemConfig(): Promise<SystemConfig> {
  return getJson(`${BASE}/system/config`, "Failed to fetch system config");
}

/**
 * Ask the backend to open the given URL in the host OS's default browser.
 * Only http(s) URLs are honoured server-side.
 */
export async function openExternalUrl(url: string): Promise<void> {
  await fetch(`${BASE}/system/open-url`, jsonBody({ url }));
}
