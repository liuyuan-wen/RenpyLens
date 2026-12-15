import type { ComponentProps } from "react";
import { ManagedSelect as SharedManagedSelect } from "@renpylens/ui";
import { WorkbenchGameSelect } from "./components/WorkbenchGameSelect";

export * from "@renpylens/ui";

export function ManagedSelect(
  props: ComponentProps<typeof SharedManagedSelect>,
) {
  if (props.className === "workbench-game-select")
    return <WorkbenchGameSelect {...props} />;
  return <SharedManagedSelect {...props} />;
}
