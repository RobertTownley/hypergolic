import type { ReactNode } from "react";
import {
  BoxIcon,
  FolderIcon,
  LightbulbIcon,
  MessageSquareIcon,
  RadioIcon,
  SquareTerminalIcon,
  UserIcon,
  WorkflowIcon,
} from "lucide-react";
import type { BlockKind } from "@/types/api";

export const KIND_ICONS: Record<BlockKind, ReactNode> = {
  prompt: <MessageSquareIcon />,
  role: <UserIcon />,
  skill: <LightbulbIcon />,
  tool: <SquareTerminalIcon />,
  watcher: <RadioIcon />,
  workflow: <WorkflowIcon />,
  project: <FolderIcon />,
  sandbox: <BoxIcon />,
};
