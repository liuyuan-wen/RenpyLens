import { useContext, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { CommandResults } from "../../../packages/protocol";
import { UpdateApplyContext } from "../../../desktop/src/useDesktopClose";
import { ArrowUpRight, Check, RefreshCw } from "lucide-react";
import { call, native, updateReason } from "../../../desktop/src/api";
import { DISCORD_URL } from "../../../desktop/src/links";
import { useApplication, useText, useUpdateStatus, mergeUpdateStatus, updateOfferKey } from "../../../desktop/src/state";
import {
  PageHeader,
  Group,
  Field,
  Button,
  Input,
  Switch,
  Select,
  ErrorState,
  Dialog,
  Menu,
  Textarea,
  MultiSelect,
  Slider,
  RadioGroup,
  Collapsible,
  Tabs,
  Password,
} from "../../../desktop/src/ui";
import Logs from "../../../desktop/src/pages/Logs";
import logo from "../../../assets/icon.png";
export default function Information({ page }: { page: string }) {
  const [error, setError] = useState("");
  const t = useText(),
    { data } = useApplication();
  const openLink = (url: string) => {
    setError("");
    void native.open(url).catch((err) => setError(String(err)));
  };
  if (page === "log") return <Logs />;
  return (
    <div className="page-scroll">
      <PageHeader title={t(`desktop.nav.${page}`)} />
      <div className="about-page">
        <div className="about-brand">
          <img src={logo} alt="" />
          <div>
            <h2>RenpyLens</h2>
            <p className="muted">
              {data?.version} · {t("desktop.sidebar_tagline")}
            </p>
          </div>
        </div>
        <Group title={t("settings.project")}>
          <Field label="GitHub">
            <Button
              variant="ghost"
              className="about-link"
              onClick={() =>
                openLink("https://github.com/liuyuan-wen/RenpyLens")
              }
            >
              <span>github.com/liuyuan-wen/RenpyLens</span>
              <ArrowUpRight size={14} />
            </Button>
          </Field>
          <Field label={t("settings.about_license")}>
            <span>GPL-3.0</span>
          </Field>
        </Group>
        <Group title={t("desktop.community")}>
          <Field label={t("settings.discord")}>
            <Button
              variant="ghost"
              className="about-link"
              onClick={() => openLink(DISCORD_URL)}
            >
              <span>discord.gg/c4putqY5zs</span>
              <ArrowUpRight size={14} />
            </Button>
          </Field>
          {data?.locale === "zh_CN" && (
            <Field label={t("settings.community")}>
              <span className="about-community-id">1058127921</span>
            </Field>
          )}
        </Group>
        <OnlineUpdate />
        {error && <ErrorState message={error} />}
        <p className="about-signoff muted">{t("settings.enjoy")}</p>
      </div>
    </div>
  );
}
type Offer = CommandResults["updates.online_check"];
export function formatUpdateSize(bytes: number, locale = "en-US") {
  const unit = bytes >= 1024 ** 2 ? "MiB" : bytes >= 1024 ? "KiB" : "B";
  const divisor = unit === "MiB" ? 1024 ** 2 : unit === "KiB" ? 1024 : 1;
  return `${new Intl.NumberFormat(locale.replace("_", "-"), {maximumFractionDigits: 1}).format(bytes / divisor)} ${unit}`;
}
function OnlineUpdate() {
  const t = useText(), {data} = useApplication(), query = useQueryClient();
  const status = useUpdateStatus().data;
  const {data: offer} = useQuery<Offer>({queryKey: updateOfferKey, queryFn:()=>call("updates.online_check"), enabled: false});
  const applyUpdate = useContext(UpdateApplyContext);
  const [checking,setChecking] = useState(false), [pending,setPending] = useState(false);
  const [selected,setSelected] = useState<"patch" | "full">(), [error,setError] = useState("");
  const active = status && ["downloading","verifying","staging","cancelling","applying"].includes(status.phase);
  const ready = status?.phase === "ready";
  const offerReason = offer?.status === "current" ? undefined : offer?.reason;
  const reason = error || (status?.reason === "cancelled" ? undefined : status?.reason) || offerReason;
  const kind = selected ?? status?.kind ?? offer?.preferred_kind ?? "full";
  const summary = (offer?.notes_summary?.[data?.locale || ""] ?? offer?.notes_summary?.default ?? "").slice(0,4096);
  const size = (value:number) => formatUpdateSize(value, data?.locale);
  const run = async (operation:()=>Promise<unknown>) => {
    setPending(true);setError("");
    try { await operation(); } catch(error) { setError(updateReason(error)); } finally {setPending(false);}
  };
  const check = async () => {
    setChecking(true);setError("");
    try {const value=await call("updates.online_check");query.setQueryData(updateOfferKey,value);setSelected(value.preferred_kind);}
    catch(error){setError(updateReason(error));}finally{setChecking(false);}
  };
  const start = (choice: "patch" | "full") => run(async()=>{
    if (!offer?.offer_id) return;
    setSelected(choice);
    mergeUpdateStatus(query,await call("updates.download_start",{offer_id:offer.offer_id,kind:choice}));
  });
  const reasonKey = `desktop.update.reason.${reason}`;
  const reasonText = reason && (t(reasonKey) !== reasonKey ? t(reasonKey) :
    reason === t("desktop.close.save_failed") ? reason : t("desktop.update.reason.unknown"));
  const showManual = Boolean(
    (offer && offer.status !== "current") || reason || status?.last_result
  );
  const statusLine = ready
    ? t("desktop.update.ready", { version: status.target_version || "" })
    : offer && (offer.target_version || offer.status === "current")
      ? t(offer.status === "current" ? "desktop.update_current" : "desktop.update_available", { version: offer.target_version || offer.current_version })
      : data?.version || "";
  return <Group title={t("desktop.update.title")}>
    <div className="online-update">
      <div className="update-header">
        <p role="status" className={offer || ready ? undefined : "muted"}>{statusLine}</p>
        <div className="about-actions">
          <Button onClick={()=>void check()} disabled={checking || pending || Boolean(active) || ready} aria-busy={checking}>
            <RefreshCw size={14} className={checking ? "spin" : undefined}/>{t(checking ? "desktop.update.checking" : "desktop.check_updates")}
          </Button>
          {showManual && <Button variant="ghost" onClick={()=>void run(()=>native.open(offer?.release_url || "https://github.com/liuyuan-wen/RenpyLens/releases/latest"))}>
            {t("desktop.update.manual")}<ArrowUpRight size={14}/>
          </Button>}
          {ready && <Button variant="primary" disabled={pending || !applyUpdate} onClick={()=>void run(()=>applyUpdate!(status.job_id!))}>{t("desktop.update.restart")}</Button>}
        </div>
      </div>
      {summary && <p className="update-notes">{summary}</p>}
      {offer?.status === "available" && !active && !ready && <div className="update-offer-row">
        <Select label={t("desktop.update.package")} value={kind} onChange={value=>setSelected(value as "full" | "patch")}
          disabled={pending} options={offer.packages.map(item=>({value:item.kind,label:`${t("desktop.update."+item.kind)} · ${size(item.size)}`}))}/>
        <Button variant="primary" disabled={pending} onClick={()=>void start(reason === "patch_base_changed" ? "full" : kind)}>
          {t(reason === "patch_base_changed" ? "desktop.update.download_full" : status?.phase === "cancelled" ? "desktop.update.resume" : "desktop.update.download")}
        </Button>
      </div>}
      {active && <div className="update-transfer">
        <div className="update-transfer-meta">
          <p role="status" aria-live="polite">{t("desktop.update.phase."+status.phase)}</p>
          <span className="muted">{t("desktop.update.bytes",{received:size(status.received_bytes),total:size(status.total_bytes)})}</span>
        </div>
        <progress aria-label={t("desktop.update.progress")} max={status.total_bytes || 1} value={status.received_bytes}/>
        {status.job_id && status.phase !== "applying" && <div className="about-actions"><Button disabled={pending || status.phase === "cancelling"}
          onClick={()=>void run(async()=>mergeUpdateStatus(query,await call("updates.cancel",{job_id:status.job_id!})))}>{t("common.cancel")}</Button></div>}
      </div>}
      {status?.phase === "cancelled" && <p role="status" className="muted">{t("desktop.update.phase.cancelled")}</p>}
      {reasonText && <ErrorState message={reasonText}/>}
      {status?.last_result && <p role="status" className="muted">{t("desktop.update.result."+status.last_result.result,{version:status.last_result.version})}</p>}
    </div>
  </Group>;
}
export function Components() {
  const [checked, setChecked] = useState(true),
    [open, setOpen] = useState(false),
    [choice, setChoice] = useState("dark"),
    [number, setNumber] = useState("1");
  const choices = [
    { value: "dark", label: "Dark" },
    { value: "light", label: "Light" },
    { value: "disabled", label: "Unavailable", disabled: true },
    {
      value: "long",
      label: "A long option that should stay inside the available window width",
    },
  ];
  return (
    <div className="page-scroll">
      <PageHeader title="RenpyLens Components" />
      <Group title="Shared SDK controls">
        <Field label="Multiple choices">
          <MultiSelect
            label="Multiple choices"
            value={checked ? ["dark"] : []}
            options={choices}
            onChange={(values) => setChecked(values.includes("dark"))}
          />
        </Field>
        <Field label="Slider">
          <Slider
            label="Slider"
            value={Number(number)}
            min={0}
            max={2}
            step={0.5}
            onChange={(value) => setNumber(String(value))}
          />
        </Field>
        <Field label="Password">
          <Password label="Password" value={choice} onChange={setChoice} />
        </Field>
        <RadioGroup
          label="Radio options"
          value={choice}
          options={choices.slice(0, 2)}
          onChange={setChoice}
        />
        <Collapsible title="Collapsible">
          <Input aria-label="Collapsible input" />
        </Collapsible>
        <Tabs
          label="Tabs"
          tabs={[
            { id: "one", label: "First", content: <p>First panel</p> },
            { id: "two", label: "Second", content: <p>Second panel</p> },
          ]}
        />
      </Group>
      <Group title="Buttons">
        <div className="component-grid">
          <Button>Default</Button>
          <Button variant="primary">
            <Check size={13} />
            Primary
          </Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="danger">Delete</Button>
          <Button disabled>Disabled</Button>
        </div>
      </Group>
      <Group title="Dropdowns and menus">
        <Field label="Select">
          <Select
            label="Select"
            value={choice}
            onChange={setChoice}
            options={choices}
          />
        </Field>
        <Field label="Actions">
          <Menu
            label="Actions"
            items={choices.map((item) => ({
              id: item.value,
              label: item.label,
              disabled: item.disabled,
              onSelect: () => setChoice(item.value),
            }))}
          />
        </Field>
        <Field label="Toggle menu">
          <Menu
            label="Toggle menu"
            items={[
              {
                id: "checked",
                label: "Checked option",
                checked,
                onSelect: () => setChecked(!checked),
              },
            ]}
          />
        </Field>
        <Field label="Disabled select">
          <Select
            label="Disabled select"
            value="dark"
            onChange={() => {}}
            options={choices}
            disabled
          />
        </Field>
        <Field label="Disabled menu">
          <Menu label="Disabled menu" items={[]} disabled />
        </Field>
      </Group>
      <Group title="Fields">
        <Field label="Text">
          <Input aria-label="Text" placeholder="Placeholder" />
        </Field>
        <Field label="Switch">
          <Switch label="Switch" checked={checked} onChange={setChecked} />
        </Field>
        <Field label="Number">
          <Input
            aria-label="Number"
            type="number"
            min={0}
            max={2}
            step={0.5}
            value={number}
            onChange={(event) => setNumber(event.target.value)}
          />
        </Field>
        <Field label="Disabled input">
          <Input aria-label="Disabled input" value="Disabled" disabled />
        </Field>
        <Field label="Multiline">
          <Textarea aria-label="Multiline" placeholder="Multiple lines" />
        </Field>
        <Field label="Invalid" error="Please enter a valid value">
          <Input aria-label="Invalid" />
        </Field>
      </Group>
      <ErrorState message="Connection unavailable" />
      <Button onClick={() => setOpen(true)}>Open dialog</Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Dialog title"
        description="Keyboard navigation and focus are managed by Radix."
      >
        <Input aria-label="Dialog input" />
      </Dialog>
    </div>
  );
}
