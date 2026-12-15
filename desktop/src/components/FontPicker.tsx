import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { VirtualList } from "@renpylens/ui/data";
import { call } from "../api";
import { useApplication, useText } from "../state";
import { Button, Dialog, ErrorState, Input, Loading } from "../ui";
import type { FontPreview, Settings, SystemFont } from "../../../packages/protocol";

type Preferences = { observation_since?: Record<string, number> };
export function librarySettings(settings: Settings) {
  const plugins = (settings.plugins || {}) as Record<string, Preferences>;
  const fonts = plugins["renpylens.fonts"] || {};
  return { fonts, update: (patch: Preferences) => ({ ...plugins, "renpylens.fonts": { ...fonts, ...patch } }) };
}
function fileOf(id: string) {
  const match = /^(system-face|import):(.+)#\d+$/.exec(id);
  return match ? decodeURIComponent(match[2]) : "";
}
function choice(font: SystemFont) {
  return { ...font, family: fileOf(font.id) ? font.id : font.family };
}
export function directoryItems(rows: SystemFont[], locale: string, search: string) {
  const grouped = new Map<string, {font: SystemFont; aliases: string[]}>();
  for (const font of rows) {
    const group = grouped.get(font.id);
    if (group) group.aliases.push(font.family);
    else grouped.set(font.id, {font, aliases: [font.family]});
  }
  const counts = new Map<string, number>();
  for (const {font} of grouped.values()) {
    const key = font.family+"\n"+font.style;
    counts.set(key, (counts.get(key) || 0)+1);
  }
  const fold = (text: string) => text.normalize("NFKC").toLocaleLowerCase(locale);
  const collator = new Intl.Collator(locale, {numeric:true, sensitivity:"base"});
  return [...grouped.values()].filter(({font,aliases}) => fold([...aliases,font.style].join(" ")).includes(fold(search)))
    .map(({font}) => ({...font, source: counts.get(font.family+"\n"+font.style)! > 1 ? fileOf(font.id).split(/[\\/]/).pop() : ""}))
    .sort((a,b) => collator.compare(a.family,b.family) || collator.compare(a.style,b.style) || a.id.localeCompare(b.id));
}

export function Coverage({preview}: {preview: FontPreview}) {
  const t = useText();
  return <p className="muted" aria-live="polite">{preview.missing ? t("fonts.sample_missing",{count:preview.missing})
    : t(preview.ready ? "fonts.sample_covered" : "fonts.sample_fallback")}</p>;
}

export function useSample(value: string) {
  const [sample,set] = useState(value);
  useEffect(() => {const timer = setTimeout(() => set(value),220); return () => clearTimeout(timer);},[value]);
  return sample;
}

export default function FontPicker({ targetLang, category, onChoose, onClose }: {
  targetLang: string; category: string;
  onChoose: (font: SystemFont) => Promise<boolean>; onClose: () => void;
}) {
  const t = useText(), query = useQueryClient(), {data} = useApplication();
  const locale = (data?.locale || "en_US").replace("_","-");
  const [search, setSearch] = useState(""), [trial,setTrial] = useState("");
  const sample = useSample(trial);
  const [selected, setSelected] = useState<SystemFont>(), [busy,setBusy] = useState(false), [error,setError] = useState("");
  const fonts = useQuery({ queryKey: ["system-fonts",locale], queryFn: () => call("fonts.system"), staleTime: 60_000 });
  const items = useMemo(() => directoryItems(fonts.data || [],locale,search),[fonts.data,locale,search]);
  const args = { target_lang:targetLang,category, family:selected ? choice(selected).family : "", style:selected?.style || "" };
  const check = useQuery({queryKey:["font-check",args],queryFn:()=>call("fonts.check",args),enabled:!!selected});
  const preview = useQuery({queryKey:["font-picker-preview",args,sample],queryFn:()=>call("fonts.preview",{...args,text:sample}),enabled:!!selected});
  async function run(action:()=>Promise<void>) {
    setBusy(true);setError("");
    try {await action();} catch(err) {
      setError(String(err));
    } finally {setBusy(false);}
  }
  const item = (font:typeof items[number]) => <Button key={font.id} variant="item" className="font-picker-item"
    aria-pressed={selected?.id===font.id} title={font.source ? fileOf(font.id) : undefined}
    onClick={() => setSelected(font)}>{font.family}<span className="muted">{[font.style, font.source].filter(Boolean).join(" · ")}</span></Button>;
  return <Dialog open onOpenChange={open=>!open && !busy && onClose()} title={t("fonts.local")} className="font-picker"
    footer={<Button variant="primary" disabled={!selected || busy || !check.data?.available || !preview.data || trial!==sample}
      onClick={()=>void run(async()=>{if (selected && await onChoose(choice(selected))) onClose();})}>{t("common.confirm")}</Button>}>
    <Input aria-label={t("fonts.search")} placeholder={t("fonts.search")} value={search} onChange={e=>setSearch(e.target.value)}/>
    {fonts.isPending ? <Loading/> : fonts.error ? <ErrorState message={String(fonts.error)} retry={()=>void fonts.refetch()}/> :
      items.length <= 5 ? <div style={{marginBlock:12}}>{items.map(item)}</div>
      : <VirtualList items={items} itemKey={font=>font.id} estimateSize={42} render={item}/>}
    {selected && <div aria-live="polite" className="font-picker-preview">
      <Input aria-label={t("fonts.trial")} placeholder={t("fonts.trial")} value={trial} onChange={e=>setTrial(e.target.value)}/>
      {(check.isPending || preview.isPending) && <Loading/>}
      {preview.data && <><img className="font-preview" src={preview.data.image} alt={preview.data.text}/><Coverage preview={preview.data}/></>}
      {check.data && <p className="muted">{check.data.missing ? t("fonts.local_missing",{count:check.data.missing})+" "+check.data.examples : t("fonts.coverage_complete")}</p>}
      {check.data && !check.data.ready && <Button onClick={()=>void run(async()=>{
        await call("fonts.download",{target_lang:targetLang,category});await query.invalidateQueries({queryKey:["font-downloads"]});
      })}>{t("fonts.download")}</Button>}
      {(check.error || preview.error) && <ErrorState message={String(check.error || preview.error)}/>}
    </div>}
    {error && <ErrorState message={error}/>}
  </Dialog>;
}
