import { settingConstraints } from "../../packages/protocol";
import { useEffect, useRef, useState } from "react";
import { capabilityProvider } from './features/availability';
import { Eye, EyeOff, RefreshCw } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { call } from "./api";
import { useApplication, useSettings, useText } from "./state";
import {
  Field,
  Input,
  Textarea,
  Switch,
  Select,
  ManagedSelect,
  IconButton,
  Button,
} from "./ui";
import type { Provider, InitialState, Settings } from "./domain";
import { normalizeProviderModel, selectedProviderModel } from "./providers";

function useManagedOptions(
  group: string,
  defaults: string[],
  values: string[],
  choose: (value: string) => Record<string, unknown>,
  remove: (value: string, fallback: string) => Record<string, unknown>,
  normalize: (value: string) => string = (value) => value,
) {
  const { data } = useApplication(),
    { drafts, flush, error: settingsError } = useSettings(),
    query = useQueryClient(),
    t = useText();
  const [error, setError] = useState("");
  const [settingsBlocked, setSettingsBlocked] = useState(false);
  const stored = (drafts.custom_select_options ??
    data?.settings.custom_select_options ??
    {}) as Record<string, string[]>;
  const presets = [...new Set(defaults.map(normalize))].filter(Boolean);
  const custom = [...new Set([...(stored[group] || []), ...values].map(normalize))].filter(
    (value) => value && !presets.includes(value),
  );
  const save = async (options: string[], fields: Record<string, unknown>) => {
    setError("");
    setSettingsBlocked(false);
    if (!(await flush())) {
      setSettingsBlocked(true);
      return false;
    }
    try {
      const current = query.getQueryData<InitialState>([
        "application",
      ])!.settings;
      const result = await call("settings.patch", {
        fields: {
          ...fields,
          custom_select_options: {
            ...current.custom_select_options,
            [group]: options,
          },
        },
      });
      query.setQueryData<InitialState>(["application"], (old) =>
        old ? { ...old, settings: result.values } : old,
      );
      if ("custom_openai_channels" in fields)
        void query.invalidateQueries({ queryKey: ["application"] });
      return true;
    } catch (err) {
      setError(String(err));
      return false;
    }
  };
  return {
    options: [
      ...presets.map((value) => ({ value, removable: false })),
      ...custom.map((value) => ({ value, removable: true })),
    ],
    onSelect: (value: string) => save(custom, choose(value)),
    onAdd: (value: string) => save([...new Set([...custom, normalize(value)])], choose(normalize(value))),
    onRemove: (value: string) => {
      const remaining = custom.filter((item) => item !== value);
      return save(
        remaining,
        remove(value, [...presets, ...remaining][0] || ""),
      );
    },
    error: error || (settingsBlocked ? settingsError : ""),
    messages: {
      add: t("desktop.option_add"),
      remove: t("desktop.option_remove"),
      value: t("desktop.option_value"),
      exists: t("desktop.option_exists"),
      choose: t("desktop.option_choose"),
      cancel: t("common.cancel"),
    },
  };
}

import { Password } from "@renpylens/ui";
export { Password } from "@renpylens/ui";

export function OverlayFontInput() {
  const { data } = useApplication(),
    { drafts } = useSettings(),
    t = useText();
  const value = String(drafts.font_family ?? data?.settings.font_family ?? "");
  const defaults =
    data?.capabilities.platform === "macos"
      ? ["PingFang SC", "Helvetica"]
      : data?.capabilities.platform === "windows"
        ? ["Microsoft YaHei", "Microsoft YaHei UI", "Segoe UI"]
        : ["Noto Sans CJK SC", "DejaVu Sans"];
  const options = useManagedOptions(
    "overlay_fonts",
    defaults,
    [value],
    (next) => ({ font_family: next }),
    (deleted, fallback) => (value === deleted ? { font_family: fallback } : {}),
  );
  const label = t("overlay.font");
  return (
    <ManagedSelect
      {...options}
      label={label}
      value={value}
      messages={{
        ...options.messages,
        title: t("desktop.option_add_title", { label }),
      }}
    />
  );
}

export function LanguageInput({
  field,
}: {
  field: "source_lang" | "target_lang";
}) {
  const { data } = useApplication(),
    { drafts } = useSettings(),
    t = useText();
  const source = field === "source_lang";
  const value = String(
    drafts[field] ?? data?.settings[field] ?? (source ? "auto" : ""),
  );
  const options = useManagedOptions(
    source ? "source_languages" : "languages",
    source ? ["auto"] : data?.translation_languages || [],
    [value],
    (value) => ({ [field]: value }),
    (deleted, fallback) => (value === deleted ? { [field]: fallback } : {}),
  );
  const label = t(
    field === "source_lang"
      ? "settings.source_language"
      : "settings.target_language",
  );
  return (
    <ManagedSelect
      {...options}
      options={options.options.map((option) => ({
        ...option,
        label:
          source && option.value === "auto"
            ? t("desktop.auto_detect")
            : option.value,
      }))}
      label={label}
      messages={{
        ...options.messages,
        title: t("desktop.option_add_title", { label }),
      }}
      value={value}
    />
  );
}

export const defaultCharacterGenders = ["unknown", "male", "female", "other"];

export function characterGenderLabel(gender: string, t: ReturnType<typeof useText>) {
  return defaultCharacterGenders.includes(gender) ? t(`characters.${gender}`) : gender;
}

export function GenderInput({
  value,
  onChange,
  label,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
  disabled?: boolean;
}) {
  const t = useText();
  const options = useManagedOptions(
    "character_genders",
    defaultCharacterGenders,
    [],
    () => ({}),
    () => ({}),
  );
  return (
    <ManagedSelect
      {...options}
      label={label}
      value={value}
      disabled={disabled}
      options={options.options.map((option) => ({
        ...option,
        label: characterGenderLabel(option.value, t),
      }))}
      messages={{
        ...options.messages,
        title: t("desktop.option_add_title", {
          label: t("characters.gender"),
        }),
      }}
      onSelect={async (next) => {
        onChange(next);
        return true;
      }}
      onAdd={async (next) => {
        if (!(await options.onAdd(next))) return false;
        onChange(next);
        return true;
      }}
      onRemove={async (removed) => {
        if (!(await options.onRemove(removed))) return false;
        if (value === removed) onChange("unknown");
        return true;
      }}
    />
  );
}

export function FetchModelsButton({
  providerId,
  fields,
  onModels,
}: {
  providerId: string;
  fields?: { url: string; api_key: string };
  onModels: (models: string[]) => Promise<void>;
}) {
  const { flush, error: settingsError } = useSettings(),
    t = useText();
  const {data}=useApplication();
  const provider=capabilityProvider(data,'builtin.channel');
  const token=providerId==='builtin' ? `${provider?.plugin_id}:${provider?.generation}` : providerId;
  const current=useRef(token);current.current=token;
  const active=useRef(true);
  useEffect(()=>{active.current=true;return ()=>{active.current=false;};},[]);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const fetch = async () => {
    setFetching(true);
    setError("");
    setMessage("");
    try {
      if (!(await flush())) return;
      const received = await call("translation.models", {
        provider_id: providerId,
        fields: fields ?? {},
      });
      if (!active.current || current.current !== token) return;
      const models = providerId === "builtin"
        ? [...new Set(received.map((model) => normalizeProviderModel(providerId, model)))]
        : received;
      if (!models.length) throw new Error(t("desktop.models_empty"));
      await onModels(models);
      setMessage(t("desktop.models_fetched", { count: models.length }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setFetching(false);
    }
  };
  return (
    <div className="model-fetch">
      <Button disabled={fetching} onClick={() => void fetch()}>
        <RefreshCw
          size={14}
          style={
            fetching ? { animation: "spin 1s linear infinite" } : undefined
          }
        />
        {t(fetching ? "desktop.fetching_models" : "desktop.fetch_models")}
      </Button>
      {error || settingsError ? (
        <small role="alert" className="error-text">
          {error || settingsError}
        </small>
      ) : (
        message && (
          <small role="status" className="muted">
            {message}
          </small>
        )
      )}
    </div>
  );
}

export function ModelSetting({ provider }: { provider: Provider }) {
  const { data } = useApplication(),
    { drafts } = useSettings(),
    query = useQueryClient(),
    t = useText();
  const channels = (drafts.custom_openai_channels ??
    data?.settings.custom_openai_channels ??
    []) as Record<string, string>[];
  const custom = channels.find((item) => item.id === provider.id);
  const field = `${provider.id}_model`;
  const value = selectedProviderModel(provider, data?.settings, drafts);
  const choose = (next: string) =>
    custom
      ? {
          custom_openai_channels: channels.map((item) =>
            item.id === provider.id ? { ...item, model: next } : item,
          ),
        }
      : { [field]: next };
  const options = useManagedOptions(
    `models:${provider.id}`,
    data?.settings.provider_models?.[provider.id] ??
      provider.recommended_models ??
      [],
    [value],
    choose,
    (deleted, fallback) => (value === deleted ? choose(fallback) : {}),
    (model) => normalizeProviderModel(provider.id, model),
  );
  const label = t("main.model");
  return (
    <Field label={label}>
      <div className="model-control">
        <ManagedSelect
          {...options}
          options={options.options.map((option) => ({
            ...option,
            label:
              provider.id === "builtin" && option.value === "模型1"
                ? t("engine.model1")
                : provider.id === "builtin"
                ? option.value.replace(/^妯″瀷\s*(\d+)$/, "Model $1")
                : option.value,
          }))}
          label={label}
          value={value}
          messages={{
            ...options.messages,
            title: t("desktop.option_add_title", { label }),
          }}
        />
        <FetchModelsButton
          providerId={provider.id}
          onModels={async (models) => {
            const current = query.getQueryData<InitialState>([
              "application",
            ])!.settings;
            const result = await call("settings.patch", {
              fields: {
                provider_models: {
                  ...current.provider_models,
                  [provider.id]: models,
                },
              },
            });
            query.setQueryData<InitialState>(["application"], (old) =>
              old ? { ...old, settings: result.values } : old,
            );
          }}
        />
      </div>
    </Field>
  );
}

export function Setting({
  field,
  label,
  hint,
  type = "text",
  options,
  min,
  max,
  step,
  wide,
  unit,
  placeholder,
}: {
  field: string;
  label: string;
  hint?: string;
  type?: string;
  options?: Array<{ label: string; value: string }>;
  min?: number;
  max?: number;
  step?: number;
  wide?: boolean;
  unit?: string;
  placeholder?: string;
}) {
  const { data } = useApplication(),
    { drafts, patch, error } = useSettings();
  const value = field in drafts ? drafts[field] : data?.settings[field];
  min ??= settingConstraints[field]?.min;
  max ??= settingConstraints[field]?.max;
  return (
    <Field
      label={label}
      hint={hint}
      error={field in drafts ? error : undefined}
      wide={wide || type === "textarea"}
    >
      {type === "switch" ? (
        <Switch
          label={label}
          checked={Boolean(value)}
          onChange={(next) => patch(field, next, true)}
        />
      ) : type === "select" ? (
        <Select
          label={label}
          value={String(value ?? "")}
          options={options || []}
          onChange={(next) =>
            patch(
              field,
              field === "log_retention_days" ? Number(next) : next,
              true,
            )
          }
        />
      ) : type === "textarea" ? (
        <Textarea
          aria-label={label}
          value={String(value ?? "")}
          onChange={(e) => patch(field, e.target.value)}
        />
      ) : type === "password" ? (
        <Password
          label={label}
          value={String(value ?? "")}
          onChange={(next) => patch(field, next)}
          placeholder={placeholder}
        />
      ) : (
        <Input
          aria-label={label}
          value={String(value ?? "")}
          type={type}
          unit={unit}
          min={min}
          max={max}
          step={step}
          placeholder={placeholder}
          onChange={(e) =>
            patch(
              field,
              type === "number" && e.target.value !== ""
                ? Number(e.target.value)
                : e.target.value,
            )
          }
        />
      )}
    </Field>
  );
}
