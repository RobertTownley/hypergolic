export interface StructuredCommandPill {
  key: string;
  value: string;
  danger?: boolean;
}

export interface ParsedStructuredCommand {
  command: string;
  isProd: boolean;
  pills: StructuredCommandPill[];
  execLine: string | null;
}

const SINGLE_QUOTED_JSON_RE = /^([a-zA-Z0-9_./-]+)\s+'(\{[\s\S]*\})'\s*$/;
const RAW_JSON_CMD_RE = /^([a-zA-Z0-9_./-]+)\s+(\{[\s\S]*\})\s*$/;
const PROD_RE = /(?:^|[-_./])prod(?:uction)?(?:$|[-_./\d])/i;
const NONPROD_RE = /(?:nonprod|non-prod|staging|dev|-np\b)/i;

function isProdValue(value: string): boolean {
  return PROD_RE.test(value) && !NONPROD_RE.test(value);
}

function formatArgToken(arg: string): string {
  return /\s/.test(arg) ? JSON.stringify(arg) : arg;
}

export function parseStructuredCommand(input: string): ParsedStructuredCommand | null {
  const trimmed = input.trim();
  const match = SINGLE_QUOTED_JSON_RE.exec(trimmed) ?? RAW_JSON_CMD_RE.exec(trimmed);
  if (!match) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(match[2]);
  } catch {
    return null;
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  const obj = parsed as Record<string, unknown>;
  const keys = Object.keys(obj);
  if (keys.length === 0) return null;

  let isProd = false;
  const pills: StructuredCommandPill[] = [];
  let execLine: string | null = null;

  for (const [key, val] of Object.entries(obj)) {
    if (key === "args" && Array.isArray(val) && val.every((v) => typeof v === "string")) {
      execLine = val.map(formatArgToken).join(" ");
      continue;
    }
    if (typeof val === "string" || typeof val === "number" || typeof val === "boolean") {
      const str = String(val);
      if (str.length > 64) return null;
      const danger = (key === "env" || key === "environment" || key === "cluster") && isProdValue(str);
      if (danger) isProd = true;
      pills.push({ key, value: str, danger });
      continue;
    }
    return null;
  }

  if (pills.length === 0 && !execLine) return null;

  return {
    command: match[1],
    isProd,
    pills,
    execLine,
  };
}
