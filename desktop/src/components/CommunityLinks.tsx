import { native } from "../api";
import { AFDIAN_URL, DISCORD_URL, PATREON_URL } from "../links";
import { IconButton } from "../ui";
import { AfdianIcon, DiscordIcon, PatreonIcon } from "./BrandIcons";
import { useText } from "../state";

export function CommunityLinks({
  onError,
}: {
  onError: (message: string) => void;
}) {
  const t = useText();
  const open = (url: string) =>
    void native.open(url).catch((error) => onError(String(error)));
  return (
    <div className="community-links">
      <IconButton label="Discord" onClick={() => open(DISCORD_URL)}>
        <DiscordIcon />
      </IconButton>
      <IconButton label="Patreon" onClick={() => open(PATREON_URL)}>
        <PatreonIcon />
      </IconButton>
      <IconButton label={t("membership.afdian")} onClick={() => open(AFDIAN_URL)}>
        <AfdianIcon />
      </IconButton>
    </div>
  );
}
