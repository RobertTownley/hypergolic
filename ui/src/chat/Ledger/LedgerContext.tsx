import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode, type RefObject } from "react";
import type { GitDelta, RoleOutputSpec } from "@/types/api";
import type { LedgerCall } from "./ledgerModel";

export type InspectedItem =
  | { kind: "call"; id: string; call: LedgerCall }
  | { kind: "thinking"; id: string; blocks: string[]; sequence?: number | [number, number] }
  | { kind: "diff"; id: string; delta: GitDelta; sequence?: number | [number, number] };

interface LedgerContextValue {
  viewportRef: RefObject<HTMLDivElement | null>;
  live: boolean;
  roleOutput?: RoleOutputSpec | null;
  onQuickReply?: (text: string) => void;
  inspected: InspectedItem | null;
  inspect: (call: LedgerCall) => void;
  toggleInspect: (call: LedgerCall) => void;
  toggleInspectThinking: (id: string, blocks: string[], sequence?: number | [number, number]) => void;
  toggleInspectDiff: (id: string, delta: GitDelta, sequence?: number | [number, number]) => void;
  closeInspector: () => void;
}

const LedgerContext = createContext<LedgerContextValue | null>(null);

export function LedgerProvider({
  viewportRef,
  live = false,
  roleOutput,
  onQuickReply,
  children,
}: {
  viewportRef: RefObject<HTMLDivElement | null>;
  live?: boolean;
  roleOutput?: RoleOutputSpec | null;
  onQuickReply?: (text: string) => void;
  children: ReactNode;
}) {
  const [inspected, setInspected] = useState<InspectedItem | null>(null);
  const toggleItem = useCallback(
    (next: InspectedItem) => setInspected((open) => (open?.id === next.id ? null : next)),
    [],
  );
  const inspect = useCallback((call: LedgerCall) => setInspected({ kind: "call", id: call.id, call }), []);
  const toggleInspect = useCallback(
    (call: LedgerCall) => toggleItem({ kind: "call", id: call.id, call }),
    [toggleItem],
  );
  const toggleInspectThinking = useCallback(
    (id: string, blocks: string[], sequence?: number | [number, number]) =>
      toggleItem({ kind: "thinking", id, blocks, sequence }),
    [toggleItem],
  );
  const toggleInspectDiff = useCallback(
    (id: string, delta: GitDelta, sequence?: number | [number, number]) =>
      toggleItem({ kind: "diff", id, delta, sequence }),
    [toggleItem],
  );
  const closeInspector = useCallback(() => setInspected(null), []);
  const value = useMemo(
    () => ({
      viewportRef,
      live,
      roleOutput,
      onQuickReply,
      inspected,
      inspect,
      toggleInspect,
      toggleInspectThinking,
      toggleInspectDiff,
      closeInspector,
    }),
    [
      viewportRef,
      live,
      roleOutput,
      onQuickReply,
      inspected,
      inspect,
      toggleInspect,
      toggleInspectThinking,
      toggleInspectDiff,
      closeInspector,
    ],
  );
  return <LedgerContext.Provider value={value}>{children}</LedgerContext.Provider>;
}

/**
 * Keeps an open inspector on the call it was opened from as that call changes:
 * inspect a running command and the result landing rebuilds the ledger into a
 * new object, which the inspector would otherwise never see.
 */
export function useInspectorSync(call: LedgerCall) {
  const { inspected, inspect } = useLedgerContext();
  useEffect(() => {
    if (inspected?.kind === "call" && inspected.id === call.id && inspected.call !== call) {
      inspect(call);
    }
  }, [call, inspected, inspect]);
}

export function useLedgerContext() {
  const ctx = use(LedgerContext);
  if (!ctx) throw new Error("useLedgerContext must be used inside LedgerProvider");
  return ctx;
}

export function useOptionalLedgerContext() {
  return use(LedgerContext);
}
