import React from "react";
import type { LucideIcon } from "lucide-react";
import { ContributionRegistry } from "@renpylens/web-sdk/registry";
import type { CommandName } from "../../../packages/protocol";
import type { ModuleServices } from "./index";
export interface BuiltinModule {
  id: string;
  generation?: number;
  label?: string;
  icon: LucideIcon;
  nav?: "main" | "bottom" | "hidden";
  settings?: Array<{
    id: string;
    page: "application" | "translation";
    owner?: string;
    label?: string;
    generation?: number;
    content?: React.ReactNode;
    render: React.ComponentType<{children?: React.ReactNode}>;
  }>;
  commands?: CommandName[];
  page: React.ComponentType<{ services: ModuleServices; module: BuiltinModule }>;
}

export const uiModules = new ContributionRegistry<BuiltinModule>();
export type SettingsSection = NonNullable<BuiltinModule['settings']>[number];
export const uiSettings = new ContributionRegistry<SettingsSection>();
export function useModules() { return React.useSyncExternalStore(uiModules.subscribe, uiModules.values); }
