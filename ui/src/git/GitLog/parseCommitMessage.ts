export interface ParsedCommitMessage {
  subject: string;
  ticket: string | null;
  additions: number | null;
  deletions: number | null;
}

const SIZE_TAG_RE = /^\[(?:Bite-Sized|XS|Small|Medium|Large|XL)\]\s*/i;
const DIFFSTAT_RE = /^\[\+(\d+)\/-(\d+)\]\s*/;
const TICKET_RE = /^([A-Z]{2,10})-(\d+)(?::|\s+-|\s)\s*/;
const NON_TICKET_PREFIXES = new Set([
  "UTF", "HTTP", "HTTPS", "SHA", "MD", "ISO", "RFC", "PEP",
  "ES", "TLS", "SSL", "TCP", "UDP", "IP", "ASCII", "BASE",
  "AES", "RSA", "JWT", "EC", "CVE",
]);

export function parseCommitMessage(raw: string): ParsedCommitMessage {
  let rest = raw.trim();
  let additions: number | null = null;
  let deletions: number | null = null;

  let matched = true;
  while (matched) {
    matched = false;
    const sizeMatch = SIZE_TAG_RE.exec(rest);
    if (sizeMatch) {
      rest = rest.slice(sizeMatch[0].length);
      matched = true;
    }
    const statMatch = DIFFSTAT_RE.exec(rest);
    if (statMatch) {
      additions = Number(statMatch[1]);
      deletions = Number(statMatch[2]);
      rest = rest.slice(statMatch[0].length);
      matched = true;
    }
  }

  let ticket: string | null = null;
  const ticketMatch = TICKET_RE.exec(rest);
  if (ticketMatch && !NON_TICKET_PREFIXES.has(ticketMatch[1])) {
    ticket = `${ticketMatch[1]}-${ticketMatch[2]}`;
    rest = rest.slice(ticketMatch[0].length);
  }

  return {
    subject: rest || raw.trim(),
    ticket,
    additions,
    deletions,
  };
}

export function filterCommitRefs(rawRefs: string): string[] {
  const refs = rawRefs
    .split(",")
    .map((r) => r.trim())
    .filter(Boolean);
  const hasOriginBranch = refs.some((r) => r.startsWith("origin/") && r !== "origin/HEAD");
  return hasOriginBranch ? refs.filter((r) => r !== "origin/HEAD") : refs;
}
