import { useState } from "react";
import { ArrowUpRight, Check, RefreshCw } from "lucide-react";
import { call, native } from "../../../desktop/src/api";
import { DISCORD_URL } from "../../../desktop/src/links";
import { useApplication, useText } from "../../../desktop/src/state";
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
import { OpenConfigDirectoryButton } from "../../../desktop/src/components/OpenConfigDirectoryButton";
export default function Information({ page }: { page: string }) {
  const [update, setUpdate] = useState<{
      available: boolean;
      tag_name: string;
      html_url: string;
    } | null>(null),
    [error, setError] = useState(""),
    [checking, setChecking] = useState(false);
  const t = useText(),
    { data } = useApplication();
  const openLink = (url: string) => {
    setError("");
    void native.open(url).catch((err) => setError(String(err)));
  };
  const checkUpdates = async () => {
    setChecking(true);
    setError("");
    setUpdate(null);
    try {
      setUpdate(await call("updates.check"));
    } catch (err) {
      setError(String(err));
    } finally {
      setChecking(false);
    }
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
              {data?.version} · {t("desktop.tagline")}
            </p>
            <p className="about-description">
              {t("settings.about_description")}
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
        <div className="about-actions">
          <Button
            onClick={() => void checkUpdates()}
            disabled={checking}
            aria-busy={checking}
          >
            <RefreshCw size={14} className={checking ? "spin" : undefined} />
            {t("desktop.check_updates")}
          </Button>
          <OpenConfigDirectoryButton onError={setError} />
        </div>
        {update && (
          <div className="about-update" role="status">
            <p>
              {t(
                update.available
                  ? "desktop.update_available"
                  : "desktop.update_current",
                { version: update.tag_name },
              )}
            </p>
            {update.available && (
              <Button onClick={() => openLink(update.html_url)}>
                {t("dialog.update_open_release")}
                <ArrowUpRight size={14} />
              </Button>
            )}
          </div>
        )}
        {error && <ErrorState message={error} />}
        <p className="about-signoff muted">{t("settings.enjoy")}</p>
      </div>
    </div>
  );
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
