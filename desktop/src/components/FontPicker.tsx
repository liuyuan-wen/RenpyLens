import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { VirtualList } from "@renpylens/ui/data";
import { call } from "../api";
import { useText } from "../state";
import { Button, Dialog, ErrorState, Input, Loading } from "../ui";
import type { SystemFont } from "../../../packages/protocol";

export default function FontPicker({ targetLang, category, onChoose, onClose }: {
  targetLang: string; category: string;
  onChoose: (font: SystemFont) => Promise<boolean>; onClose: () => void;
}) {
  const t = useText(), query = useQueryClient();
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<SystemFont>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fonts = useQuery({ queryKey: ["system-fonts"], queryFn: () => call("fonts.system"), staleTime: 60_000 });
  const check = useQuery({
    queryKey: ["font-check", targetLang, category, selected?.id],
    queryFn: () => call("fonts.check", { target_lang: targetLang, category, family: selected!.family, style: selected!.style }),
    enabled: Boolean(selected),
  });
  const preview = useQuery({
    queryKey: ["font-picker-preview", targetLang, category, selected?.id],
    queryFn: () => call("fonts.preview", { target_lang: targetLang, category, family: selected!.family, style: selected!.style }),
    enabled: Boolean(selected),
  });
  const items = (fonts.data ?? []).filter(font => `${font.family} ${font.style}`.toLocaleLowerCase().includes(search.toLocaleLowerCase()));
  return <Dialog open onOpenChange={open => !open && !busy && onClose()} title={t("fonts.local")}
    className="font-picker" footer={<Button variant="primary" disabled={!selected || busy || !check.data?.available}
      onClick={async () => {
        setBusy(true); setError("");
        try { if (await onChoose(selected!)) onClose(); }
        catch (err) { setError(String(err)); }
        finally { setBusy(false); }
      }}>{t("common.confirm")}</Button>}>
    <Input aria-label={t("fonts.search")} placeholder={t("fonts.search")} value={search} onChange={e => setSearch(e.target.value)} />
    {fonts.isPending ? <Loading /> : fonts.error ? <ErrorState message={String(fonts.error)} retry={() => void fonts.refetch()} /> :
      <VirtualList items={items} itemKey={font => font.id} estimateSize={42} render={font =>
        <Button variant="item" className="font-picker-item" aria-pressed={selected?.id === font.id}
          onClick={() => setSelected(font)}>{font.family}<span className="muted">{font.style}</span></Button>} />}
    {selected && <div aria-live="polite" className="font-picker-preview">
      {check.isPending || preview.isPending ? <Loading /> : null}
      {check.data && <p className="muted">{check.data.missing ? t("fonts.local_missing", { count: check.data.missing }) : t("fonts.coverage_complete")}</p>}
      {check.data && !check.data.ready && <><p className="muted">{t("fonts.fallback_needed")}</p>
        <Button onClick={async () => {
          setError("");
          try { await call("fonts.download", { target_lang: targetLang, category });
            await query.invalidateQueries({ queryKey: ["font-downloads"] });
          } catch (err) { setError(String(err)); }
        }}>{t("fonts.download")}</Button></>}
      {preview.data && <img className="font-preview" src={preview.data.image} alt={preview.data.text} />}
      {(check.error || preview.error) && <ErrorState message={String(check.error || preview.error)} />}
    </div>}
    {error && <ErrorState message={error} />}
  </Dialog>;
}
