import { useState, type ComponentProps } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw } from "lucide-react";
import { call } from "../api";
import { useApplication, useSettings, useText } from "../state";
import { Button, ErrorState, Field, Group, Loading, Select, Switch } from "../ui";
import FontPicker from "../components/FontPicker";
import type { FontAdaptation, FontPreset, GameFont } from "../../../packages/protocol";

export const fontCategories = ["sans", "serif", "hand", "heavy", "pixel", "fantasy"];
function FontSection({title,actions,children}:ComponentProps<typeof Group>) {
  return <section className="font-settings-part"><header><h3>{title}</h3>{actions}</header>{children}</section>;
}
const mb = (size: number) => `${(size / 1048576).toFixed(1)} MB`;

function FontStatus({ language, category, preset, override }: { language: string; category: string; preset: FontPreset; override?: { family: string; style: string } }) {
  const t = useText();
  const check = useQuery({ queryKey: ["font-check", language, category, override, preset.ready],
    queryFn: () => call("fonts.check", { target_lang: language, category, ...override! }), enabled: Boolean(override) });
  return <span className="muted">{override && check.data && !check.data.available ? t("fonts.local_unavailable") :
    t((override ? check.data?.ready : preset.ready) ? "fonts.ready" : "fonts.not_downloaded")}</span>;
}

function FontPreview({ language, category, preset, revision }: { language: string; category: string; preset: FontPreset; revision: string }) {
  const t = useText();
  const preview = useQuery({
    queryKey: ["font-preview", language, category, revision, preset.ready],
    queryFn: () => call("fonts.preview", { target_lang: language, category }),
    enabled: preset.ready || Boolean(revision), staleTime: Infinity,
  });
  const image = preview.data?.image || preset.preview;
  return <>{image && <img className="font-preview" src={image} alt={preview.data?.text || preset.name} />}
    {preview.data && !preview.data.ready && <p className="muted">{t("fonts.fallback_needed")}</p>}
    {preview.error && <ErrorState message={String(preview.error)} retry={() => void preview.refetch()} />}</>;
}

export default function FontSettings({ contained = false }: { contained?: boolean }) {
  const Section=contained ? FontSection : Group;
  const t = useText(), { data } = useApplication(), settings = useSettings(), query = useQueryClient();
  const [target, setTarget] = useState(data?.settings.target_lang || "English");
  const [picker, setPicker] = useState<string>();
  const [error, setError] = useState("");
  const config = (settings.drafts.font_adaptation ?? data?.settings.font_adaptation ?? { enabled: false, overrides: {} }) as FontAdaptation;
  const resources = useQuery({ queryKey: ["font-catalog", target], queryFn: () => call("fonts.catalog", { target_lang: target }) });
  const jobs = useQuery({ queryKey: ["font-downloads"], queryFn: () => call("fonts.status"),
    refetchInterval: q => q.state.data?.some(job => job.state === "downloading") ? 700 : false });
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
  const activeJobs = jobs.data?.filter(job => job.language === locale && job.state === "downloading") ?? [];
  const assetIds = new Set(Object.values(presets ?? {}).flatMap(preset => preset.assets.filter(a => !a.ready).map(a => a.id)));
  const bytes = new Map(Object.values(presets ?? {}).flatMap(preset => preset.assets.map(a => [a.id, a.size] as const)));
  const missing = [...assetIds].reduce((sum, id) => sum + (bytes.get(id) ?? 0), 0);
  const controls = <>
    <Field label={t("fonts.enable")}><Switch label={t("fonts.enable")} checked={config.enabled}
      onChange={enabled => settings.patch("font_adaptation", { ...config, enabled }, true)} /></Field>
    <Field label={t("fonts.language")}>
      <div className="compact-control"><Select label={t("fonts.language")} value={target} onChange={setTarget}
        options={(data?.translation_languages ?? []).map(value => ({ value, label: value }))} /></div>
    </Field>
  </>;
  return <>
    {contained
      ? <section className="font-settings-part">{controls}</section>
      : <Group title={t("fonts.title")} description={t("fonts.hint")}>{controls}</Group>}
    <Section title={t("fonts.presets")} actions={<Button disabled={!presets || !missing || activeJobs.length > 0} onClick={() => void download()}>
      <Download size={14} />{t("fonts.download_language")}{missing > 0 && ` · ${mb(missing)}`}</Button>}>
      {resources.isPending ? <Loading /> : resources.error ? <ErrorState message={String(resources.error)} retry={() => void resources.refetch()} /> :
        <p className="muted" aria-live="polite">{t("fonts.ready_count", { count: readyCount })}</p>}
      <div className="font-presets">{presets && fontCategories.map(category => {
        const preset = presets[category];
        const override = config.overrides[locale]?.[category];
        const job = activeJobs.find(job => !job.category || job.category === category);
        const failed = jobs.data?.filter(job => job.language === locale && job.category === category && job.state === "failed").slice(-1)[0];
        return <section className="font-preset" key={category}>
          <div className="font-preset-heading"><div><h3>{t(`fonts.category.${category}`)}</h3>
            <p>{override ? `${override.family} · ${override.style}` : preset.name}</p></div>
            <FontStatus language={target} category={category} preset={preset} override={override} /></div>
          {(preset.assets.length > 1 || override || preset.substitute) && <p className="muted">{t(preset.substitute ? "fonts.body_substitute" : "fonts.with_fallback")}</p>}
          <FontPreview language={target} category={category} preset={preset} revision={override ? JSON.stringify(override) : ""} />
          <div className="actions font-preset-actions">
            <Button onClick={() => setPicker(category)}>{t("fonts.local")}</Button>
            {override && <Button variant="ghost" onClick={() => {
              const values = { ...config.overrides[locale] }; delete values[category];
              settings.patch("font_adaptation", { ...config, overrides: { ...config.overrides, [locale]: values } }, true);
            }}><RotateCcw size={13} />{t("fonts.restore")}</Button>}
            {!preset.ready && <Button disabled={Boolean(job)} onClick={() => void download(category)}><Download size={13} />{t("fonts.download")} · {mb(preset.missing_bytes)}</Button>}
          </div>
          <details><summary>{t("fonts.details")}</summary>{preset.assets.map(asset => <p className="muted" key={asset.id}>
            {asset.name} · {asset.version} · {asset.license}<br />{asset.source}</p>)}
            {locale === "zh_Hant" && category === "fantasy" && <p className="muted">{t("fonts.tc_fallback")}</p>}</details>
          {failed && !job && <ErrorState message={failed.error} retry={() => void download(category)} />}
        </section>;
      })}</div>
      <div aria-live="polite">{activeJobs.map(job => <div className="font-download" key={job.id}>
        <span>{t("fonts.downloading")} · {mb(job.done)} / {mb(job.total)}</span>
        <progress value={job.done} max={Math.max(1, job.total)} />
        <Button onClick={() => void run(() => call("fonts.cancel", { id: job.id }))}>{t("common.cancel")}</Button>
      </div>)}</div>
      {jobs.data?.filter(job => job.language === locale && !job.category && job.state === "failed").slice(-1).map(job => <ErrorState key={job.id} message={job.error} retry={() => void download()} />)}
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
  const t = useText();
  const rows = useQuery({ queryKey: ["game-fonts", game], queryFn: () => call("fonts.game_fonts", { game_id: game }), enabled: active });
  return <div className="game-fonts-panel">
    {rows.isPending && <Loading />}
    {rows.error && <ErrorState message={String(rows.error)} retry={() => void rows.refetch()} />}
    {rows.data?.length === 0 && <p className="muted">{t("fonts.no_game_fonts")}</p>}
    {rows.data?.map(row => <GameFontRow key={row.id} game={game} active={active} font={row} />)}
  </div>;
}

function GameFontRow({ game, active, font }: { game: string; active: boolean; font: GameFont }) {
  const t = useText(), { data } = useApplication(), query = useQueryClient();
  const [error, setError] = useState("");
  const preview = useQuery({ queryKey: ["game-font-preview", game, font?.id, font?.override, data?.settings.target_lang, data?.settings.font_adaptation],
    queryFn: () => call("fonts.preview", { game_id: game, font_id: font!.id, category: font!.override || font!.category, target_lang: data!.settings.target_lang }), enabled: active && Boolean(font && data) });
  const original = useQuery({ queryKey: ["game-font-preview", game, font?.id, "original"],
    queryFn: () => call("fonts.preview", { game_id: game, font_id: font!.id, category: font!.category,
      target_lang: data!.settings.target_lang, original: true, text: font!.sample }), enabled: active && Boolean(font?.available && font.sample && data) });
  return <section className="font-preset">
      <div className="font-preset-heading"><h3>{font.family} {font.style}</h3>
        <Select label={t("fonts.classification")} value={font.override || "auto"} onChange={async value => {
          setError("");
          try { await call("fonts.classify", { game_id: game, id: font.id, category: value === "auto" ? "" : value });
            await query.invalidateQueries({ queryKey: ["game-fonts", game] });
          } catch (err) { setError(String(err)); }
        }} options={[{ value: "auto", label: `${t("fonts.auto")} · ${t(`fonts.category.${font.category}`)}` },
          ...fontCategories.map(value => ({ value, label: t(`fonts.category.${value}`) }))]} /></div>
      <p className="muted">{font.sample}</p>{!font.confident && !font.override && <p className="muted">{t("fonts.unconfirmed")}</p>}
    {original.data && <img className="font-preview" src={original.data.image} alt={original.data.text} />}
    {preview.data && <><img className="font-preview" src={preview.data.image} alt={preview.data.text} />
      {!preview.data.ready && <p className="muted">{t("fonts.not_downloaded")}</p>}</>}
    {(error || preview.error || original.error) && <ErrorState message={error || String(preview.error || original.error)} />}
  </section>;
}
