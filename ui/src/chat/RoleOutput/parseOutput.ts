import type { OutcomeUiSpec, RoleOutputSpec } from "@/types/api";

export interface ParsedRoleOutput {
  outcome: string;
  data: Record<string, unknown>;
  outcomeSpec?: OutcomeUiSpec;
}

export interface StreamingPreview {
  outcome: string | null;
  outcomeSpec?: OutcomeUiSpec;
  body: string;
  isJson: boolean;
}

const PRIMARY_BODY_KEYS = ["message", "summary", "question", "reason"];

export function parseStructuredOutput(
  text: string,
  spec?: RoleOutputSpec | null,
): ParsedRoleOutput | null {
  const trimmed = text.trim();
  if (!trimmed.startsWith("{") || !trimmed.endsWith("}")) return null;
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  const data = parsed as Record<string, unknown>;
  const outcome = data.outcome;
  if (typeof outcome !== "string" || !outcome) return null;

  const outcomeSpec = spec?.outcomes[outcome];
  if (spec && !outcomeSpec) return null;
  return { outcome, data, outcomeSpec };
}

/**
 * Extracts a JSON string value for *key* from a possibly-incomplete JSON object,
 * decoding standard JSON escapes as tokens stream in.
 */
function extractPartialJsonString(partial: string, key: string): string | null {
  const keyPattern = new RegExp(`"${key}"\\s*:\\s*"`);
  const match = keyPattern.exec(partial);
  if (!match) return null;

  let i = match.index + match[0].length;
  let out = "";
  while (i < partial.length) {
    const ch = partial[i];
    if (ch === '"') return out;
    if (ch === "\\") {
      if (i + 1 >= partial.length) return out;
      const next = partial[i + 1];
      switch (next) {
        case '"':
          out += '"';
          i += 2;
          break;
        case "\\":
          out += "\\";
          i += 2;
          break;
        case "/":
          out += "/";
          i += 2;
          break;
        case "n":
          out += "\n";
          i += 2;
          break;
        case "r":
          out += "\r";
          i += 2;
          break;
        case "t":
          out += "\t";
          i += 2;
          break;
        case "b":
          out += "\b";
          i += 2;
          break;
        case "f":
          out += "\f";
          i += 2;
          break;
        case "u": {
          if (i + 6 > partial.length) return out;
          const hex = partial.slice(i + 2, i + 6);
          if (/^[0-9a-fA-F]{4}$/.test(hex)) {
            out += String.fromCharCode(parseInt(hex, 16));
            i += 6;
          } else {
            return out;
          }
          break;
        }
        default:
          out += next;
          i += 2;
          break;
      }
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
}

export function extractStreamingPreview(
  partial: string,
  spec?: RoleOutputSpec | null,
): StreamingPreview {
  const trimmed = partial.trimStart();
  if (!trimmed.startsWith("{")) {
    return { outcome: null, body: partial, isJson: false };
  }

  const outcomeMatch = /"outcome"\s*:\s*"([^"]+)"/.exec(trimmed);
  const outcome = outcomeMatch ? outcomeMatch[1] : null;
  const outcomeSpec = outcome ? spec?.outcomes[outcome] : undefined;

  const candidateKeys: string[] = [];
  if (outcomeSpec) {
    for (const field of outcomeSpec.fields) {
      if (
        field.name &&
        (field.component === "markdown" || field.component === "callout" || field.component === "text")
      ) {
        candidateKeys.push(field.name);
      }
    }
  }
  for (const key of PRIMARY_BODY_KEYS) {
    if (!candidateKeys.includes(key)) candidateKeys.push(key);
  }

  for (const key of candidateKeys) {
    const value = extractPartialJsonString(trimmed, key);
    if (value !== null) {
      return { outcome, outcomeSpec, body: value, isJson: true };
    }
  }

  return { outcome, outcomeSpec, body: "", isJson: true };
}
