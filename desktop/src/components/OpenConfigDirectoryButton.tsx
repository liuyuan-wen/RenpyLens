import { FolderOpen } from "lucide-react";
import { native } from "../api";
import { useText } from "../state";
import { Button } from "../ui";

export function OpenConfigDirectoryButton({
  onError,
}: {
  onError: (message: string) => void;
}) {
  const t = useText();
  return (
    <Button
      onClick={() => {
        onError("");
        void native
          .window("open_config_directory")
          .catch((err) => onError(String(err)));
      }}
    >
      <FolderOpen size={14} />
      {t("common.open_config")}
    </Button>
  );
}
