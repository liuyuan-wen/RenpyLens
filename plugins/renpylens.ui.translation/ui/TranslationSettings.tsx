import Settings from "../../../desktop/src/pages/Settings";
export default function TranslationSettings(props: Omit<Parameters<typeof Settings>[0], "page">) {
  return <Settings {...props} page="translation" />;
}
