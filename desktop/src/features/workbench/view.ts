import type { WorkbenchView } from "../../../../packages/protocol";

type OptionalViewFields = "splitRatio" | "textTab" | "association" | "legacyArchive";
export type ViewState = Required<Omit<WorkbenchView, OptionalViewFields>> & Pick<WorkbenchView, OptionalViewFields>;
export const defaultWorkbenchTab = "characters";
export const initial: ViewState = {
  tab: defaultWorkbenchTab,
  game: "",
  search: "",
  status: "all",
  page: 0,
  selected: null,
  characterId: null,
  draft: "",
  scroll: 0,
  legacyArchive: undefined,
};
