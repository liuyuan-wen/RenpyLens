import { useEffect, useState, type ComponentProps } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw } from "lucide-react";
import { call, subscribe } from "../api";
import { useApplication, useSettings, useText } from "../state";
import { Button, ErrorState, Field, Group, Loading, Select, Switch } from "../ui";
import FontPicker, { Coverage, librarySettings, useSample } from "../components/FontPicker";
import type { FontAdaptation, FontPreset, GameFont } from "../../../packages/protocol";

export const fontCategories = ["sans", "serif", "hand", "heavy", "pixel", "fantasy"];
function FontSection({title,actions,children}:ComponentProps<typeof Group>) {
  return <section className="font-settings-part"><header><h3>{title}</h3>{actions}</header>{children}</section>;
}
const working = (state: string) => ["downloading","verifying","preparing"].includes(state);

function FaceName({family}: {family:string}) {
  const {data}=useApplication();
  const stable = /^(system-face|import):/.test(family);
  const fonts=useQuery({queryKey:["system-fonts",(data?.locale || "en_US").replace("_","-")],queryFn:()=>call("fonts.system"),enabled:stable,staleTime:60_000});
  return <>{stable ? fonts.data?.find(f=>f.id===family)?.family || decodeURIComponent(family.split("#")[0].split(":").slice(1).join(":")).split(/[\\/]/).pop() : family}</>;
}
const mb = (size: number) => `${(size / 1048576).toFixed(1)} MB`;

function FontStatus({ language, category, preset, override }: { language: string; category: string; preset: FontPreset; override?: { family: string; style: string } }) {
  const t = useText();
  const check = useQuery({ queryKey: ["font-check", language, category, override, preset.ready],
    queryFn: () => call("fonts.check", { target_lang: language, category, ...override! }), enabled: Boolean(override) });
  if (override && check.data) return <span className="muted">{!check.data.available ? t("fonts.local_unavailable") :
    check.data.missing ? t("fonts.local_missing",{count:check.data.missing})+" "+check.data.examples : t("fonts.coverage_complete")}</span>;
  return <span className="muted">{t(preset.ready ? "fonts.ready" : preset.assets.some(a=>a.ready) ? "fonts.partial" : "fonts.not_downloaded")}</span>;
}

function FontPreview({ language, category, preset, revision, sample }: { language: string; category: string; preset: FontPreset; revision: string; sample:string }) {
  const t = useText();
  const preview = useQuery({
    queryKey: ["font-preview", language, category, revision, preset.assets.map(a=>a.ready),sample],
    queryFn: () => call("fonts.preview", { target_lang: language, category, ...(sample && {text:sample}) }),
    enabled: preset.assets.some(a=>a.ready) || Boolean(revision) || Boolean(sample), staleTime: Infinity,
  });
  const image = preview.data?.image || (!sample && preset.preview);
  return <>{image && <img className="font-preview" src={image} alt={preview.data?.text || preset.name} />}
    {preview.data && <Coverage preview={preview.data}/>}
    {!preview.data && image && <p className="muted">{t("fonts.catalog_sample")}</p>}
    {preview.error && <ErrorState message={String(preview.error)} retry={() => void preview.refetch()} />}</>;
}

function engineReceipt(rows:GameFont[] | undefined,category?:string) {
  const reported=(rows || []).filter(row=>(!category || (row.override || row.category)===category) && typeof row.engine_state==="string");
  const row=reported.find(row=>row.engine_state==="unrenderable") || reported.find(row=>row.engine_state==="pending") || reported[0];
  return row && {state:String(row.engine_state),reason:String(row.engine_reason || "")};
}

function useGameRows(game:string,active:boolean,enabled?:boolean) {
  const query=useQueryClient();
  useEffect(()=>{
    if (!active) return;
    let disposed=false, off:(()=>void)|undefined;
    void subscribe((...[method,payload])=>{
      if (method==="fonts" && (!payload.game_id || payload.game_id===game)) {
        void query.invalidateQueries({queryKey:["observed-game-fonts",game]});
        void query.invalidateQueries({queryKey:["observed-font-preview",game]});
      }
    }).then(stop=>{if(disposed) stop(); else off=stop;});
    return ()=>{disposed=true;off?.();};
  },[active,game,query]);
  return useQuery({ queryKey: ["observed-game-fonts", game,enabled], queryFn: () => call("fonts.game_fonts", { game_id: game }), enabled: active });
}

export default function FontSettings({ contained = false }: { contained?: boolean }) {
  const Section=contained ? FontSection : Group;
  const t = useText(), { data } = useApplication(), settings = useSettings(), query = useQueryClient();
  const [browse, setBrowse] = useState("");
  const [trial,setTrial] = useState("");
  const sample=useSample(trial), current=(data?.scope?.game_id && data.scope.target_lang) || data?.settings.target_lang || "English";
  const target = browse || current;
  const [picker, setPicker] = useState<string>();
  const [error, setError] = useState("");
  const config = (settings.drafts.font_adaptation ?? data?.settings.font_adaptation ?? { enabled: false, overrides: {} }) as FontAdaptation;
  const liveGame=data?.scope?.game_id || "";
  const observed=useGameRows(liveGame,!!liveGame && !!data?.game_connected && target===current,config.enabled);
  const resources = useQuery({ queryKey: ["font-catalog", target], queryFn: () => call("fonts.catalog", { target_lang: target }) });
  const jobs = useQuery({ queryKey: ["font-downloads"], queryFn: () => call("fonts.status"),
    refetchInterval: q => q.state.data?.some(job => working(job.state)) ? 700 : false });
  const refresh = () => {
    void query.invalidateQueries({ queryKey: ["font-catalog"] });
    void query.invalidateQueries({ queryKey: ["font-downloads"] });
    void query.invalidateQueries({ queryKey: ["font-preview"] });
  };
  const run = async (action: () => Promise<unknown>) => {
    setError("");
    try { await action(); refresh(); } catch (err) { setError(String(err)); }
  };
  const download = (category = "") => run(() => call("fonts.download", { target_lang: target, category }));
  const presets = resources.data?.presets;
  const locale = resources.data?.id || "";
  const localChecks = useQueries({ queries: fontCategories.map(category => {
    const override = config.overrides[locale]?.[category];
    return { queryKey: ["font-check", target, category, override, presets?.[category]?.ready],
      queryFn: () => call("fonts.check", { target_lang: target, category, ...override! }), enabled: Boolean(override) };
  }) });
  const readyCount = fontCategories.filter((category, index) => config.overrides[locale]?.[category]
    ? localChecks[index].data?.ready : presets?.[category]?.ready).length;
  const activeJobs = jobs.data?.filter(job => job.language === locale && working(job.state)) ?? [];
  const assetIds = new Set(Object.values(presets ?? {}).flatMap(preset => preset.assets.filter(a => !a.ready).map(a => a.id)));
  const bytes = new Map(Object.values(presets ?? {}).flatMap(preset => preset.assets.map(a => [a.id, a.size] as const)));
  const missing = [...assetIds].reduce((sum, id) => sum + (bytes.get(id) ?? 0), 0);
  const controls = <>
    <Field label={t("fonts.enable")}><Switch label={t("fonts.enable")} checked={config.enabled}
      onChange={enabled => settings.patch("font_adaptation", { ...config, enabled }, true)} /></Field>
    <Field label={t("fonts.language")}>
      <div className="compact-control"><Select label={t("fonts.language")} value={target} onChange={value=>setBrowse(value===current ? "" : value)}
        options={(data?.translation_languages ?? []).map(value => ({ value, label: value }))} /></div>
    </Field>
    {browse && <p className="muted">{t("fonts.browse_only")} <Button variant="ghost" onClick={()=>setBrowse("")}>{t("fonts.follow")}</Button></p>}
  </>;
  return <>
    {contained
      ? <section className="font-settings-part">{controls}</section>
      : <Group title={t("fonts.title")} description={t("fonts.hint")}>{controls}</Group>}
    <Section title={t("fonts.presets")} actions={<Button disabled={!presets || !missing || activeJobs.length > 0} onClick={() => void download()}>
      <Download size={14} />{t("fonts.download_language")}{missing > 0 && ` · ${mb(missing)}`}</Button>}>
      {resources.isPending ? <Loading /> : resources.error ? <ErrorState message={String(resources.error)} retry={() => void resources.refetch()} /> :
        <p className="muted" aria-live="polite">{t("fonts.ready_count", { count: readyCount })}</p>}
      <input aria-label={t("fonts.trial")} placeholder={t("fonts.trial")} value={trial} onChange={e=>setTrial(e.target.value)}/>
      <div className="font-presets">{presets && fontCategories.map(category => {
        const preset = presets[category];
        const override = config.overrides[locale]?.[category];
        const job = activeJobs.find(job => !job.category || job.category === category);
        const engine=target===current && data?.game_connected ? engineReceipt(observed.data,category) : undefined;
        const latest = jobs.data?.filter(job => job.language === locale && (!job.category || job.category === category)).slice(-1)[0];
        const failed = latest?.category && ["failed","partial"].includes(latest.state) ? latest : undefined;
        return <section className="font-preset" key={category}>
          <div className="font-preset-heading"><div><h3>{t(`fonts.category.${category}`)}</h3>
            <p>{override ? <><FaceName family={override.family}/> · {override.style}</> : preset.name}</p></div>
            <FontStatus language={target} category={category} preset={preset} override={override} /></div>
          {(preset.assets.length > 1 || override || preset.substitute) && <p className="muted">{t(preset.substitute ? "fonts.body_substitute" : "fonts.with_fallback")}</p>}
          {preset.assets.some(a=>a.ready) && !preset.ready && <p className="muted">{t("fonts.partial")} · {preset.assets.filter(a=>!a.ready).map(a=>a.name).join(", ")}</p>}
          {engine && <p className="muted">{t("fonts.engine_state")} · {t("fonts."+engine.state)} {engine.reason}</p>}
          <FontPreview sample={sample} language={target} category={category} preset={preset} revision={override ? JSON.stringify(override) : ""} />
          <div className="actions font-preset-actions">
            <Button onClick={() => setPicker(category)}>{t("fonts.local")}</Button>
            {override && <Button variant="ghost" onClick={() => {
              const values = { ...config.overrides[locale] }; delete values[category];
              settings.patch("font_adaptation", { ...config, overrides: { ...config.overrides, [locale]: values } }, true);
            }}><RotateCcw size={13} />{t("fonts.restore")}</Button>}
            {!preset.ready && <Button disabled={Boolean(job)} onClick={() => void download(category)}><Download size={13} />{t("fonts.download")} · {mb(preset.missing_bytes)}</Button>}
          </div>
          <details><summary>{t("fonts.details")}</summary>{preset.assets.map(asset => <p className="muted" key={asset.id}>
            {asset.name} · {t(asset.ready ? "fonts.ready" : "fonts.not_downloaded")} · {asset.version} · {asset.license}<br />{asset.source}</p>)}
            {locale === "zh_Hant" && category === "fantasy" && <p className="muted">{t("fonts.tc_fallback")}</p>}</details>
          {failed && !job && <ErrorState message={failed.error} retry={() => void download(category)} />}
        </section>;
      })}</div>
      <div aria-live="polite">{activeJobs.map(job => <div className="font-download" key={job.id}>
        <span>{t("fonts."+job.state)} · {mb(job.done)}{job.total>0 && " / "+mb(job.total)}</span>
        <progress value={job.total ? job.done : undefined} max={job.total || undefined} />
        <Button onClick={() => void run(() => call("fonts.cancel", { id: job.id }))}>{t("common.cancel")}</Button>
      </div>)}</div>
      {jobs.data?.filter(job => job.language === locale && !job.category).slice(-1).filter(job=>["failed","partial"].includes(job.state)).map(job => <ErrorState key={job.id} message={job.error} retry={() => void download()} />)}
      {jobs.data?.filter(job=>job.language===locale).slice(-1).map(job=>job.state==="cancelled" && <p key={job.id}>{t("fonts.cancelled")}</p>)}
      {(error || settings.error) && <ErrorState message={error || settings.error} />}
    </Section>
    {picker && <FontPicker key={`${target}/${picker}`} targetLang={target} category={picker} onClose={() => setPicker(undefined)}
      onChoose={async font => {
        settings.patch("font_adaptation", { ...config, overrides: { ...config.overrides, [locale]: {
          ...config.overrides[locale], [picker]: { family: font.family, style: font.style },
        } } });
        return settings.flush(["font_adaptation"]);
      }} />}
  </>;
}

export function GameFontsPanel({ game, active }: { game: string; active: boolean }) {
  const t = useText(), { data } = useApplication(), settings = useSettings();
  const [choosing, setChoosing] = useState(false), [clearError,setClearError]=useState("");
  const query=useQueryClient();
  const language = (data?.scope?.game_id === game && data.scope.target_lang) || data?.settings.target_lang || "English";
  const scope = "@game/" + game + "/" + language;
  const config = (settings.drafts.font_adaptation ?? data?.settings.font_adaptation) as FontAdaptation | undefined;
  const selected = config?.overrides[scope]?.default;
  const gameScopes = Object.keys(config?.overrides || {}).filter(key=>key.startsWith("@game/"+game+"/"));
  const change = async (font?: {family: string; style: string}) => {
    if (!config) return false;
    const overrides = {...config.overrides};
    if (font) overrides[scope] = {default: {family: font.family, style: font.style}};
    else for (const key of gameScopes) delete overrides[key];
    settings.patch("font_adaptation", {...config, overrides});
    return settings.flush(["font_adaptation"]);
  };
  const rows=useGameRows(game,active,config?.enabled);
  return <div className="game-fonts-panel">
    <Field label={t("fonts.local")}><Button disabled={!config} onClick={() => setChoosing(true)}>
      {selected ? <FaceName family={selected.family}/> : t("fonts.local")}</Button>
      {gameScopes.length>0 && <Button variant="ghost" onClick={() => void change()}>{t("fonts.inherit")}</Button>}</Field>
    {choosing && <FontPicker targetLang={language} category="sans" onClose={() => setChoosing(false)} onChoose={change} />}
    {rows.isPending && <Loading />}
    {rows.error && <ErrorState message={String(rows.error)} retry={() => void rows.refetch()} />}
    {rows.data?.length === 0 && <p className="muted">{t(config?.enabled ? "fonts.pending" : "fonts.adaptation_disabled")}</p>}
    {!!rows.data?.length && <Button variant="ghost" onClick={async()=>{
      try {
        const snapshot=await call("settings.get"), prefs=librarySettings(snapshot.values);
        await call("settings.patch",{expected_revision:snapshot.revision,fields:{plugins:prefs.update({
          observation_since:{...prefs.fonts.observation_since,[game]:Date.now()}})}});
        await query.invalidateQueries({queryKey:["observed-game-fonts",game]});setClearError("");
      } catch(err) {setClearError(String(err));}
    }}>{t("fonts.clear_observations")}</Button>}
    {clearError && <ErrorState message={clearError}/>}

    {rows.data?.map(row => <GameFontRow key={row.id} game={game} active={active} font={row} />)}
  </div>;
}

function GameFontRow({ game, active, font }: { game: string; active: boolean; font: GameFont }) {
  const t = useText(), { data } = useApplication(), query = useQueryClient();
  const [error, setError] = useState("");
  const language=(data?.scope?.game_id===game && data.scope.target_lang) || data?.settings.target_lang || "English";
  const preview = useQuery({ queryKey: ["observed-font-preview", game, font?.id, font?.override, language, data?.settings.font_adaptation],
    queryFn: () => call("fonts.preview", { game_id: game, font_id: font!.id, category: font!.override || font!.category, target_lang: language }), enabled: active && Boolean(font && data) });
  const original = useQuery({ queryKey: ["observed-font-preview", game, font?.id, "original",font.sample,font.state],
    queryFn: () => call("fonts.preview", { game_id: game, font_id: font!.id, category: font!.category,
      target_lang: language, original: true, text: font!.sample }), enabled: active && Boolean(font?.available && font.sample && data) });
  return <section className="font-preset">
      <div className="font-preset-heading"><h3>{font.family} {font.style}</h3>
        <Select label={t("fonts.classification")} value={font.override || "auto"} onChange={async value => {
          setError("");
          try { await call("fonts.classify", { game_id: game, id: font.id, category: value === "auto" ? "" : value });
            await query.invalidateQueries({ queryKey: ["observed-game-fonts", game] });
          } catch (err) { setError(String(err)); }
        }} options={[{ value: "auto", label: `${t("fonts.auto")} · ${t(`fonts.category.${font.category}`)}` },
          ...fontCategories.map(value => ({ value, label: t(`fonts.category.${value}`) }))]} /></div>
      <p className="muted">{t("fonts."+String(font.state || (font.available ? "previewable" : "metadata_only")))} {String(font.reason || "")}</p>
      {font.engine_state ? <p className="muted">{t("fonts.engine_state")} · {t("fonts."+String(font.engine_state))} {String(font.engine_reason || "")}</p> : null}
      <p className="muted">{font.sample}</p>{!font.confident && !font.override && <p className="muted">{t("fonts.unconfirmed")}</p>}
    {original.data && <img className="font-preview" src={original.data.image} alt={original.data.text} />}
    {preview.data && <><img className="font-preview" src={preview.data.image} alt={preview.data.text} />
      <Coverage preview={preview.data}/></>}
    {(error || preview.error || original.error) && <ErrorState message={error || String(preview.error || original.error)} />}
  </section>;
}
