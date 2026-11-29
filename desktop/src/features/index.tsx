import React from "react";
import { ErrorState, Loading } from "@renpylens/ui";
import type { LibraryDropHandler } from "../pages/Library";
import { ModuleSaveContext } from "./saves";
import { call, native } from "../api";
import type { CommandName, CommandParams } from "../../../packages/protocol";

export { SaveRegistry } from "./saves";
export interface ModuleServices {
  core: typeof call;
  navigate: (page: string, options?: NavigationOptions) => Promise<void>;
  pageTab?: string;
  pageGameId?: string;
  pageSection?: string;
  pageProvider?: string;
  notify: (message: string) => void;
  registerSave: (id: string, handler: (() => Promise<boolean>) | null) => void;
  flush?: () => Promise<boolean>;
  registerWorkbenchFlush: (handler: (() => Promise<boolean>) | null) => void;
  registerPageDrop: (handler: LibraryDropHandler | null) => void;
  detached: boolean;
  window: typeof native.window;
  text: (key: string) => string;
}
export type NavigationOptions = { tab?: string; gameId?: string; section?: string; provider?: string };
export { uiModules, useModules } from "./registry";
import { uiModules, uiSettings, useModules, type SettingsSection } from "./registry";

export function ModuleSettings({ page }: { page: string }) {
  const sections = React.useSyncExternalStore(uiSettings.subscribe, uiSettings.values);
  return <SettingsSections sections={sections.filter((section) => section.page === page)} />;
}

export function SettingsSections({ sections }: { sections: SettingsSection[] }) {
  return (
    <>
      {sections.map((section) => {
        const Section = section.render;
        return <div id={section.id} data-settings-section={section.id} tabIndex={-1} key={`${section.id}:${section.generation}`}><Section>{section.content}</Section></div>;
      })}
    </>
  );
}
export function executeModuleCommand<K extends CommandName>(
  moduleId: string,
  name: K,
  params: CommandParams[K],
) {
  if (
    !uiModules.values()
      .find((module) => module.id === moduleId)
      ?.commands?.includes(name)
  )
    throw new Error("Command is not contributed by this module");
  return call(name, params);
}
export class ModuleBoundary extends React.Component<
  { children: React.ReactNode },
  { error: string }
> {
  state = { error: "" };
  static getDerivedStateFromError(error: Error) {
    return { error: String(error) };
  }
  render() {
    return this.state.error ? (
      <ErrorState
        message={this.state.error}
        retry={() => this.setState({ error: "" })}
      />
    ) : (
      this.props.children
    );
  }
}
export function ModulePage({
  id,
  services,
}: {
  id: string;
  services: ModuleServices;
}) {
  const modules = useModules();
  const module = modules.find((module) => module.id === id) ?? modules[0];
  if (!module) return <Loading />;
  const Page = module.page;
  return (
    <ModuleBoundary key={`${module.id}:${module.generation}`}>
      <ModuleSaveContext.Provider value={services.registerSave}>
        <Page services={services} module={module} />
      </ModuleSaveContext.Provider>
    </ModuleBoundary>
  );
}
