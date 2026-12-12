import { FileTextIcon, FlaskConicalIcon, LoaderCircleIcon, PlugIcon, WrenchIcon } from "lucide-react";
import { SystemPromptModal } from "@/modals/SystemPromptModal";
import { SkillsModal } from "@/modals/SkillsModal";
import { ToolsModal } from "@/tools/ToolsModal";
import { Tooltip } from "@/shared/components/Tooltip";
import { Badge } from "@/shared/components/Badge";
import { useMCPSection } from "@/config/MCPSection/useMCPSection";
import type { MCPServerInfo } from "@/types/api";
import { useSkills, useTools, useSystemPrompt } from "./useSessionInfoBar";
import { cx } from "@/utils/cx";
import styles from "@/layout/RightSidebar/RightSidebar.module.css";

function mcpTooltip(server: MCPServerInfo): string {
  const parts = [`Source: ${server.source}`, `Transport: ${server.transport}`];
  if (server.connected) parts.push(`${server.tool_count} tools`);
  if (server.auth_type === "oauth") {
    if (server.auth_status === "needs_oauth") parts.push("OAuth required \u2014 enable to authorize");
    else if (server.auth_status === "ready") parts.push("OAuth: authorized");
  } else if (server.auth_type === "token") {
    if (server.auth_status === "missing_token") parts.push("API token env var not set");
    else if (server.auth_status === "ready") parts.push("Token: configured");
  }
  return parts.join(" \u00b7 ");
}

export function SessionConfigDock() {
  const mcp = useMCPSection();
  const skills = useSkills();
  const tools = useTools();
  const prompt = useSystemPrompt();
  const hasMcp = mcp.servers.length > 0;

  return (
    <div className={styles.configDock}>
      {hasMcp && mcp.expanded && (
        <div className={styles.mcpDrawer}>
          {mcp.servers.map((server) => {
            const isEnabled = mcp.enabled.includes(server.name);
            const isConnecting = mcp.connecting[server.name] ?? false;
            const isDisabled =
              !mcp.activeSessionId || mcp.streaming || server.auth_status === "missing_token";
            const dotClass = isEnabled
              ? styles.mcpDotEnabled
              : server.auth_status === "needs_oauth" || server.auth_status === "missing_token"
                ? styles.mcpDotWarn
                : "";
            return (
              <div key={server.name} className={styles.mcpRow}>
                <label className={styles.mcpLabel}>
                  {isConnecting ? (
                    <LoaderCircleIcon className={cx("icon-spin", styles.mcpSpinner)} />
                  ) : (
                    <input
                      type="checkbox"
                      checked={isEnabled}
                      onChange={() => mcp.handleToggle(server.name, isEnabled)}
                      disabled={isDisabled}
                      className={styles.mcpCheckbox}
                    />
                  )}
                  <span className={styles.mcpName}>{server.name}</span>
                  {server.auth_status === "needs_oauth" && !isEnabled && (
                    <Badge variant="warning">OAuth</Badge>
                  )}
                  {server.auth_status === "missing_token" && (
                    <Badge variant="warning">No token</Badge>
                  )}
                </label>
                <Tooltip title={mcpTooltip(server)}>
                  <span className={cx(styles.mcpDot, dotClass)} />
                </Tooltip>
              </div>
            );
          })}
        </div>
      )}

      <div className={styles.configGrid}>
        {hasMcp && (
          <button
            type="button"
            className={cx(styles.configChip, mcp.expanded && styles.configChipActive)}
            onClick={() => mcp.setExpanded(!mcp.expanded)}
            aria-expanded={mcp.expanded}
          >
            <PlugIcon className={styles.moduleIcon} />
            <span className={styles.chipTitle}>MCP</span>
            <span className={styles.chipMeta}>
              {mcp.enabled.length}/{mcp.servers.length}
            </span>
          </button>
        )}

        <button
          type="button"
          className={styles.configChip}
          onClick={skills.handleOpen}
          title={skills.activated.length > 0 ? `Active: ${skills.activated.join(", ")}` : undefined}
        >
          <FlaskConicalIcon className={styles.moduleIcon} />
          <span className={styles.chipTitle}>Skills</span>
          <span className={styles.chipMeta}>
            {skills.activated.length > 0
              ? `${skills.activated.length}/${skills.totalCount}`
              : skills.totalCount}
          </span>
        </button>

        <button type="button" className={styles.configChip} onClick={tools.handleOpen}>
          <WrenchIcon className={styles.moduleIcon} />
          <span className={styles.chipTitle}>Commands</span>
          <span className={styles.chipMeta}>{tools.toolCount}</span>
        </button>

        <button type="button" className={styles.configChip} onClick={prompt.handleOpen}>
          <FileTextIcon className={styles.moduleIcon} />
          <span className={styles.chipTitle}>Prompt</span>
          <span className={styles.chipMeta}>~{prompt.formatCount(prompt.totalTokens)}</span>
        </button>
      </div>

      {skills.modalOpen && (
        <SkillsModal
          skills={skills.skills}
          activated={skills.activated}
          onClose={skills.handleClose}
        />
      )}
      {tools.modalOpen && <ToolsModal tools={tools.tools} onClose={tools.handleClose} />}
      {prompt.modalOpen && (
        <SystemPromptModal
          parts={prompt.parts}
          totalTokens={prompt.totalTokens}
          onClose={prompt.handleClose}
        />
      )}
    </div>
  );
}
