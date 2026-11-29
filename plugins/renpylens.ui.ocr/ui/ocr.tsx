import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Camera,
  Check,
  CheckCircle2,
  CircleSlash,
  Copy,
  Cpu,
  Download,
  ImagePlus,
  Keyboard,
  Languages,
  Loader2,
  Plus,
  ScanText,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import type { InitialState, OcrState, OcrPreview } from "../../../packages/protocol";
import { call } from "../../../desktop/src/api";
import type { ModuleServices } from "../../../desktop/src/features/index";
import { useApplication, useSettings, useText } from "../../../desktop/src/state";
import {
  Button,
  Field,
  Group,
  IconButton,
  Input,
  NumberInput,
  Select,
  Progress,
  Tabs,
  Switch,
  Collapsible,
  Textarea,
  PageHeader,
  ErrorState,
} from "../../../desktop/src/ui";
import { Password } from "../../../desktop/src/forms";

export type OcrSettings = {
  provider: "local" | "openai" | "baidu" | "tencent";
  display: "position";
  interval_ms: number;
  timeout_seconds: number;
  openai: {
    url: string;
    api_key: string;
    model: string;
    instructions: string;
    max_tokens: number;
  };
  baidu: { api_key: string; secret_key: string };
  tencent: { secret_id: string; secret_key: string; region: string };
  recognition: {
    direction: string;
    merge_lines: boolean;
    merge_distance: number;
    confidence: number;
    box_threshold: number;
    unclip_ratio: number;
  };
  image: {
    scale: number;
    rotation: number;
    grayscale: boolean;
    contrast: number;
    denoise: boolean;
    invert: boolean;
    binary: string;
    threshold: number;
  };
  text: {
    rules: Array<{ enabled: boolean; source: string; replacement: string }>;
    ignore: string[];
    min_length: number;
  };
  automation: {
    mode: string;
    poll_ms: number;
    stable_ms: number;
    stable_tolerance: number;
    duplicate_tolerance: number;
    text_similarity: number;
  };
  style: {
    inherit: boolean;
    font_family: string;
    recent_fonts: string[];
    color: string;
    background: string;
    opacity: number;
    window_opacity: number;
    alignment: string;
    auto_fit: boolean;
    min_size: number;
    max_size: number;
    show_source: boolean;
  };
};

export default function OcrPage({ services }: { services?: ModuleServices }) {
  const t = useText(),
    { data } = useApplication(),
    { drafts, patch, flush, error } = useSettings();
  const query = useQueryClient();
  const [tab, setTab] = useState("use"),
    [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [modelRequest, setModelRequest] = useState<"download" | "verify">();
  const [catalog, setCatalog] = useState<string[]>([]);
  const [localConfig, setLocalConfig] = useState<OcrSettings>();
  const [invalidNumbers, setInvalidNumbers] = useState<Record<string, boolean>>(
    {},
  );
  const invalidRef = useRef(invalidNumbers);
  invalidRef.current = invalidNumbers;
  const [showImage, setShowImage] = useState(false);
  const previewGeneration = useRef(0);
  const stopGeneration = useRef(0);
  const laneGeneration = useRef<Record<string, number>>({});
  useEffect(() => {
    if (tab !== "test") return;
    return () => {
      previewGeneration.current += 1;
      void call("ocr.preview.cancel").catch(() => {});
    };
  }, [tab]);
  const status = useQuery({
    queryKey: ["ocr-status"],
    queryFn: () => call("ocr.status"),
    refetchInterval: (query) =>
      query.state.data?.models.running ||
      query.state.data?.models.recognition_download
        ? 1000
        : false,
  });
  const preview = useQuery({
    queryKey: ["ocr-preview"],
    queryFn: () => call("ocr.preview.status"),
    refetchInterval: (query) =>
      tab === "test" && (query.state.data?.busy || query.state.data?.capturing)
        ? 700
        : false,
    enabled: tab === "test",
  });
  const savedConfig = (drafts.ocr ?? data?.settings.ocr) as
    OcrSettings | undefined;
  const config = localConfig ?? savedConfig;
  const result = useQuery({
    queryKey: [
      "ocr-result",
      status.data?.session_id,
      status.data?.result_revision,
      showImage,
    ],
    queryFn: () => call("ocr.result", { include_image: showImage }),
    enabled: tab === "use" && Boolean(status.data?.active),
  });
  const previewImages = useQuery({
    queryKey: [
      "ocr-preview-images",
      preview.data?.id,
      preview.data?.image_revision,
    ],
    queryFn: () => call("ocr.preview.status", { include_images: true }),
    enabled: tab === "test" && Boolean(preview.data?.width),
  });
  useEffect(() => {
    if (
      localConfig &&
      savedConfig &&
      JSON.stringify(localConfig) === JSON.stringify(savedConfig)
    )
      setLocalConfig(undefined);
  }, [savedConfig, localConfig]);
  useEffect(() => {
    setCatalog([]);
  }, [config?.openai.url, config?.openai.api_key]);
  const imageKey = JSON.stringify(config?.image);
  const recognitionKey = JSON.stringify([
    config?.recognition,
    config?.text,
    config?.provider,
    config?.openai,
    config?.baidu,
    config?.tencent,
  ]);
  useEffect(
    () => () => {
      stopGeneration.current += 1;
      previewGeneration.current += 1;
      void query.cancelQueries({ queryKey: ["ocr-preview"] });
      query.removeQueries({ queryKey: ["ocr-result"] });
    },
    [],
  );
  useEffect(() => {
    if (tab !== "test" || !preview.data?.width) return;
    let active = true;
    const timer = setTimeout(() => {
      void (async () => {
        if (
          !Object.values(invalidRef.current).some(Boolean) &&
          (await flush(["ocr"])) &&
          active
        ) {
          await call("ocr.preview.process");
          if (active) await preview.refetch();
        }
      })().catch((e) => active && setActionError(String(e)));
    }, 250);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [imageKey, recognitionKey, preview.data?.id, preview.data?.width, tab]);
  if (!config) return null;
  const validation = (candidate: OcrSettings) => {
    const errors: Record<string, string> = {};
    if (
      candidate.openai.url &&
      !/^https?:\/\/[^/\s]+(?:\/[^\s]*)?$/.test(candidate.openai.url)
    )
      errors.endpoint = t("ocr.invalid_endpoint");
    return errors;
  };
  const fieldErrors = validation(config);
  const update = (values: Partial<OcrSettings>) => {
    // The toolbar can change display settings while this page holds a service draft.
    const latest = query.getQueryData<InitialState>(["application"])?.settings
      .ocr as OcrSettings | undefined;
    const next = {
      ...config,
      ...values,
      style: latest?.style ?? config.style,
    };
    setLocalConfig(next);
    if (!Object.keys(validation(next)).length) patch("ocr", next);
  };
  const section = <K extends keyof OcrSettings>(
    key: K,
    values: Partial<OcrSettings[K]>,
  ) => update({ [key]: { ...(config[key] as object), ...values } });
  const run = async (
    action: () => Promise<unknown>,
    save = true,
    lane = "session",
  ) => {
    const generation = previewGeneration.current;
    const stop = stopGeneration.current;
    const laneId = (laneGeneration.current[lane] ?? 0) + 1;
    laneGeneration.current[lane] = laneId;
    setActionError("");
    setBusy((current) => ({ ...current, [lane]: true }));
    try {
      if (
        save &&
        (Object.keys(fieldErrors).length ||
          Object.values(invalidRef.current).some(Boolean))
      ) {
        setActionError(t("ocr.fix_settings"));
        return;
      }
      if (save && !(await flush(["ocr"]))) return;
      if (
        stop !== stopGeneration.current ||
        (["preview", "input"].includes(lane) &&
          generation !== previewGeneration.current)
      )
        return;
      const response = await action();
      if (stop !== stopGeneration.current) return;
      if (response && typeof response === "object") {
        if ("active" in response) query.setQueryData(["ocr-status"], response);
        if (
          "image_revision" in response &&
          generation === previewGeneration.current
        )
          query.setQueryData(["ocr-preview"], response);
      }
      await Promise.all([
        status.refetch(),
        tab === "test" ? preview.refetch() : Promise.resolve(),
      ]);
    } catch (e) {
      if (
        stop === stopGeneration.current &&
        (!["preview", "input"].includes(lane) ||
          generation === previewGeneration.current)
      )
        setActionError(String(e));
    } finally {
      if (laneGeneration.current[lane] === laneId)
        setBusy((current) => ({ ...current, [lane]: false }));
    }
  };
  const runModels = (action: () => Promise<unknown>) =>
    run(action, true, "models");
  const runDownload = async (operation: "download" | "verify" | "cancel") => {
    if (operation === "cancel")
      return run(
        () => call("ocr.models", { cancel: true }),
        false,
        "download-cancel",
      );
    setModelRequest(operation);
    try {
      await run(
        () =>
          call(
            "ocr.models",
            operation === "verify" ? { verify: true } : { cancel: false },
          ),
        true,
        "download",
      );
    } finally {
      setModelRequest(undefined);
    }
  };
  const runPreview = (action: () => Promise<unknown>, save = true) => {
    if (!save) previewGeneration.current += 1;
    return run(action, save, "preview");
  };
  const runInput = (action: () => Promise<unknown>) => {
    previewGeneration.current += 1;
    return run(action, true, "input");
  };
  const numeric = (
    label: string,
    value: number,
    change: (n: number) => void,
    min: number,
    max: number,
    step = 1,
    hint?: string,
  ) => (
    <Field label={t(label)} hint={hint}>
      <NumberInput
        aria-label={t(label)}
        min={min}
        max={max}
        step={step}
        value={value}
        invalidMessage={t("ocr.invalid_number", { min, max })}
        onValidityChange={(valid) =>
          setInvalidNumbers((current) =>
            current[label] === !valid
              ? current
              : { ...current, [label]: !valid },
          )
        }
        onValueChange={change}
      />
    </Field>
  );
  const toggle = (
    label: string,
    value: boolean,
    change: (b: boolean) => void,
  ) => (
    <Field label={t(label)}>
      <Switch label={t(label)} checked={value} onChange={change} />
    </Field>
  );
  const select = (
    label: string,
    value: string | number,
    options: Array<string | number>,
    change: (s: string) => void,
    prefix = "ocr.",
    hint?: string,
  ) => (
    <Field label={t(label)} hint={hint}>
      <div className="compact-control">
        <Select
          label={t(label)}
          value={String(value)}
          onChange={change}
          options={options.map((v) => ({
            value: String(v),
            label: typeof v === "number" ? String(v) : t(prefix + v),
          }))}
        />
      </div>
    </Field>
  );
  const credential = (
    provider: "openai" | "baidu" | "tencent",
    key: string,
    label: string,
    secret = false,
  ) => {
    const value = (config[provider] as Record<string, string | number>)[
      key
    ] as string;
    const change = (v: string) => section(provider, { [key]: v });
    return (
      <Field
        key={key}
        label={label}
        error={key === "url" ? fieldErrors.endpoint : undefined}
      >
        {secret ? (
          <Password label={label} value={value} onChange={change} />
        ) : (
          <Input
            aria-label={label}
            value={value}
            onChange={(e) => change(e.target.value)}
          />
        )}
      </Field>
    );
  };
  const models = status.data?.models;
  const preparingModels = Boolean(
    modelRequest || models?.running || models?.recognition_download,
  );
  const verifyingModels =
    modelRequest === "verify" ||
    (!modelRequest && models?.running && models.phase === "verifying");
  const allModelsReady = Boolean(
    models?.det_ready && (config.provider !== "local" || models.rec_ready),
  );
  const modelFeedback = preparingModels
    ? t(verifyingModels ? "ocr.models_verifying" : "ocr.models_preparing")
    : models?.phase &&
        (models.phase === "cancelled" ||
          (allModelsReady && ["ready", "verified"].includes(models.phase)))
      ? t("ocr.models_" + models.phase + "_feedback")
      : "";
  const r = config.recognition,
    image = config.image,
    auto = config.automation;
  const p = preview.data
    ? {
        ...preview.data,
        original: previewImages.data?.original || preview.data.original,
        processed: previewImages.data?.processed || preview.data.processed,
      }
    : undefined;
  const rawText =
    p?.raw
      .map(
        (b) =>
          `${b.order + 1}. ${b.source}${b.confidence === undefined ? "" : ` (${(b.confidence * 100).toFixed(1)}%)`}`,
      )
      .join("\n") ?? "";
  const correctedText =
    p?.blocks.map((b) => `${b.order + 1}. ${b.source}`).join("\n\n") ?? "";
  const translatedText =
    p?.blocks
      .map((b) => `${b.order + 1}. ${b.translation || t("ocr.untranslated")}`)
      .join("\n\n") ?? "";
  const state = status.data;
  const allowed = (action: string) =>
    state?.actions?.includes(action) ?? Boolean(state?.active);
  const control = (
    action:
      | "pause"
      | "resume"
      | "stop"
      | "reselect"
      | "capture_current"
      | "refresh"
      | "retranslate"
      | "adjust_region",
  ) => {
    if (action === "stop") {
      stopGeneration.current += 1;
      previewGeneration.current += 1;
      setBusy((current) => ({
        ...current,
        session: false,
        input: false,
        preview: false,
      }));
    }
    return run(
      () => call("ocr.control", { action }),
      action === "capture_current" || action === "refresh",
      "control",
    );
  };
  const modelResources = (
    <section
      className="ocr-model-resources"
      aria-label={
        config.provider === "local" ? "PP-OCRv6 Small" : t("ocr.detector")
      }
    >
      <div className="ocr-model-heading">
        <span className="ocr-model-icon">
          <Cpu size={20} aria-hidden="true" />
        </span>
        <div>
          <h3>
            {config.provider === "local"
              ? "PP-OCRv6 Small"
              : t("ocr.detector")}
          </h3>
          <p>
            {t(
              config.provider === "local"
                ? "ocr.local_hint"
                : "ocr.vision_detector_hint",
            )}
          </p>
        </div>
      </div>
      <div className="ocr-model-list">
        {(config.provider === "local"
          ? (["det", "rec"] as const)
          : (["det"] as const)
        ).map((kind) => {
          const ready = models?.[kind === "det" ? "det_ready" : "rec_ready"];
          const progressing = preparingModels && models?.kind === kind;
          return (
            <div className="ocr-model-item" key={kind}>
              <div className="ocr-model-item-heading">
                <span>{t("ocr.model." + kind)}</span>
                <span className="ocr-model-badge" data-ready={Boolean(ready)}>
                  {progressing ? (
                    <Loader2 size={13} className="spin" aria-hidden="true" />
                  ) : ready ? (
                    <Check size={13} aria-hidden="true" />
                  ) : (
                    <Download size={13} aria-hidden="true" />
                  )}
                  {t(
                    progressing
                      ? "ocr.downloading"
                      : ready
                        ? "ocr.model.ready"
                        : "ocr.model.missing",
                  )}
                </span>
              </div>
              {progressing && (
                <Progress
                  value={models.done}
                  total={models.total}
                  label={`${(models.done / 1048576).toFixed(1)}${models.total ? ` / ${(models.total / 1048576).toFixed(1)}` : ""} MB`}
                />
              )}
            </div>
          );
        })}
      </div>
      <div className="ocr-model-footer">
        <div
          className="ocr-model-feedback"
          role="status"
          aria-live="polite"
          data-success={
            !preparingModels &&
            allModelsReady &&
            (models?.phase === "ready" || models?.phase === "verified")
          }
        >
          {modelFeedback && (
            <>
              {preparingModels ? (
                <Loader2 size={16} className="spin" aria-hidden="true" />
              ) : models?.phase === "cancelled" ? (
                <CircleSlash size={16} aria-hidden="true" />
              ) : (
                <CheckCircle2 size={16} aria-hidden="true" />
              )}
              <span>{modelFeedback}</span>
            </>
          )}
        </div>
        <div className="actions">
          {models?.running ? (
            <Button
              disabled={Boolean(busy["download-cancel"])}
              onClick={() => void runDownload("cancel")}
            >
              {t("common.cancel")}
            </Button>
          ) : (
            <Button
              disabled={preparingModels}
              aria-busy={Boolean(modelRequest === "download")}
              onClick={() => void runDownload("download")}
            >
              {modelRequest === "download" ? (
                <Loader2 size={16} className="spin" aria-hidden="true" />
              ) : (
                <Download size={16} aria-hidden="true" />
              )}
              {t(
                modelRequest === "download"
                  ? "ocr.models_preparing"
                  : "ocr.download",
              )}
            </Button>
          )}
          <Button
            disabled={preparingModels}
            aria-busy={Boolean(verifyingModels)}
            onClick={() => void runDownload("verify")}
          >
            {verifyingModels ? (
              <Loader2 size={16} className="spin" aria-hidden="true" />
            ) : (
              <ShieldCheck size={16} aria-hidden="true" />
            )}
            {t(verifyingModels ? "ocr.models_verifying" : "ocr.verify_models")}
          </Button>
        </div>
      </div>
      {!preparingModels && models?.error && (
        <ErrorState message={models.error} />
      )}
    </section>
  );
  const imageControls = (
    <Collapsible title={t("ocr.image_processing")}>
      <p className="muted">{t("ocr.preview_hint")}</p>
      {select("ocr.scale", image.scale, [1, 1.5, 2, 3], (v) =>
        section("image", { scale: Number(v) }),
      )}
      {select("ocr.rotation", image.rotation, [0, 90, 180, 270], (v) =>
        section("image", { rotation: Number(v) }),
      )}
      {toggle("ocr.grayscale", image.grayscale, (v) =>
        section("image", { grayscale: v }),
      )}
      {numeric(
        "ocr.contrast",
        image.contrast,
        (v) => section("image", { contrast: v }),
        0.1,
        5,
        0.1,
      )}
      {toggle("ocr.denoise", image.denoise, (v) =>
        section("image", { denoise: v }),
      )}
      {toggle("ocr.invert", image.invert, (v) =>
        section("image", { invert: v }),
      )}
      {select(
        "ocr.binary",
        image.binary,
        ["none", "auto", "manual"],
        (v) => section("image", { binary: v }),
        "ocr.binary.",
      )}
      {image.binary === "manual" &&
        numeric(
          "ocr.threshold",
          image.threshold,
          (v) => section("image", { threshold: v }),
          0,
          255,
        )}
    </Collapsible>
  );
  return (
    <div className="page-scroll ocr-page">
      <div className="ocr-content">
        <div className="ocr-session-header">
          <PageHeader
            title="OCR"
            actions={
              <>
                <Button
                  variant="ghost"
                  onClick={() =>
                    void services?.navigate("application", { tab: "shortcuts" })
                  }
                >
                  <Keyboard size={16} aria-hidden="true" />
                  {t("ocr.shortcut_settings")}
                </Button>
                <Button
                  variant="primary"
                  disabled={
                    Boolean(busy.session) ||
                    Boolean(state?.active && !allowed("reselect"))
                  }
                  onClick={() =>
                    void run(() =>
                      state?.active
                        ? call("ocr.control", { action: "reselect" })
                        : call("ocr.start", { automatic: true }),
                    )
                  }
                >
                  {t("ocr.screenshot_translation")}
                </Button>
                <Button
                  disabled={
                    !state?.active &&
                    !p?.capturing &&
                    !busy.session &&
                    !busy.input
                  }
                  onClick={() => void control("stop")}
                >
                  {t("ocr.stop")}
                </Button>
              </>
            }
          />
          <p className="muted" role="status">
            {t("ocr.provider." + config.provider)} ·{" "}
            {t(
              state?.paused
                ? "ocr.paused"
                : "ocr.stage." + (state?.stage ?? "idle"),
            )}
            {state?.region &&
              ` · ${Math.round(state.region.width)} × ${Math.round(state.region.height)}`}
            {Boolean(state?.elapsed_ms) && ` · ${state?.elapsed_ms} ms`}
            {Boolean(state?.retry_after) &&
              ` · ${t("ocr.retry_wait", { seconds: Math.ceil(state?.retry_after || 0) })}`}
          </p>
          {(error || actionError || state?.error || status.error) && (
            <ErrorState
              message={
                error || actionError || state?.error || String(status.error)
              }
            />
          )}
          {(state?.error || actionError || models?.error || p?.error) && (
            <Button onClick={() => void services?.navigate("log")}>
              {t("ocr.view_logs")}
            </Button>
          )}
        </div>
        <Tabs
          label="OCR"
          value={tab}
          onValueChange={setTab}
          variant="underline"
          tabs={[
            {
              id: "use",
              label: t("ocr.tab.use"),
              content: (
                <>
                  <Group
                    title={t("ocr.current_result")}
                    actions={
                      <div className="actions">
                        <Button
                          disabled={!state?.active}
                          onClick={() => setShowImage(!showImage)}
                        >
                          {t(showImage ? "ocr.hide_image" : "ocr.view_image")}
                        </Button>
                        <Button
                          disabled={!result.data?.blocks.length}
                          onClick={() =>
                            void run(
                              () =>
                                navigator.clipboard.writeText(
                                  result
                                    .data!.blocks.map(
                                      (b) => b.source + "\n" + b.translation,
                                    )
                                    .join("\n\n"),
                                ),
                              false,
                              "copy",
                            )
                          }
                        >
                          {t("ocr.copy_results")}
                        </Button>
                      </div>
                    }
                  >
                    {result.error && (
                      <ErrorState message={String(result.error)} />
                    )}
                    {!result.data?.blocks.length && (
                      <div className="ocr-empty-result">
                        <ScanText size={20} aria-hidden="true" />
                        <p>{t("ocr.empty_result")}</p>
                      </div>
                    )}
                    {result.data?.blocks.map((block) => (
                      <div className="ocr-result-block" key={block.id}>
                        <p>{block.source}</p>
                        <p>{block.translation || t("ocr.untranslated")}</p>
                      </div>
                    ))}
                    {showImage && result.data?.image && (
                      <img
                        className="ocr-current-image"
                        src={result.data.image}
                        alt={t("ocr.original_image")}
                      />
                    )}
                  </Group>
                  <Group title={t("ocr.tab.automatic")}>
                    <div className="ocr-fields">
                      {select(
                        "ocr.trigger",
                        auto.mode,
                        ["change", "periodic"],
                        (v) => section("automation", { mode: v }),
                      )}
                      {numeric(
                        "ocr.poll_ms",
                        auto.poll_ms,
                        (v) => section("automation", { poll_ms: v }),
                        50,
                        10000,
                        50,
                      )}
                      {auto.mode === "change" &&
                        numeric(
                          "ocr.stable_ms",
                          auto.stable_ms,
                          (v) => section("automation", { stable_ms: v }),
                          0,
                          10000,
                          50,
                        )}
                      {numeric(
                        "ocr.interval",
                        config.interval_ms,
                        (v) => update({ interval_ms: v }),
                        1000,
                        60000,
                        100,
                      )}
                    </div>
                    <Collapsible title={t("ocr.advanced")}>
                      {auto.mode === "change" &&
                        numeric(
                          "ocr.stable_tolerance",
                          auto.stable_tolerance,
                          (v) => section("automation", { stable_tolerance: v }),
                          0,
                          100,
                          0.1,
                        )}
                      {auto.mode === "change" &&
                        numeric(
                          "ocr.duplicate_tolerance",
                          auto.duplicate_tolerance,
                          (v) =>
                            section("automation", { duplicate_tolerance: v }),
                          0,
                          100,
                          0.1,
                        )}
                      {numeric(
                        "ocr.text_similarity",
                        auto.text_similarity,
                        (v) => section("automation", { text_similarity: v }),
                        0,
                        100,
                        0.1,
                      )}
                    </Collapsible>
                  </Group>
                </>
              ),
            },
            {
              id: "service",
              label: t("ocr.tab.service"),
              content: (
                <div className="ocr-service-layout">
                  <Group title={t("ocr.tab.service")}>
                    <div className="ocr-fields">
                      {select(
                        "ocr.provider",
                        config.provider,
                        ["local", "openai", "baidu", "tencent"],
                        (v) =>
                          update({ provider: v as OcrSettings["provider"] }),
                        "ocr.provider.",
                        config.provider === "local"
                          ? undefined
                          : t("ocr.cloud_hint"),
                      )}
                      {numeric(
                        "ocr.timeout",
                        config.timeout_seconds,
                        (v) => update({ timeout_seconds: v }),
                        0,
                        3600,
                        1,
                        t("ocr.timeout_hint"),
                      )}
                    </div>
                    {config.provider === "openai" && (
                      <div className="ocr-provider-config">
                        <div className="ocr-fields">
                          {credential("openai", "url", t("ocr.endpoint"))}
                          {credential("openai", "api_key", "API Key", true)}
                          {credential("openai", "model", t("ocr.model"))}
                          <Field label={t("ocr.model_list")}>
                            <div className="actions">
                              <Button
                                disabled={Boolean(busy.models)}
                                aria-busy={Boolean(busy.models)}
                                onClick={() =>
                                  void runModels(async () =>
                                    setCatalog(await call("ocr.vision_models")),
                                  )
                                }
                              >
                                {busy.models && (
                                  <Loader2
                                    size={16}
                                    className="spin"
                                    aria-hidden="true"
                                  />
                                )}
                                {t("ocr.fetch_models")}
                              </Button>
                              {catalog.length > 0 && (
                                <Select
                                  label={t("ocr.model_list")}
                                  value={config.openai.model}
                                  options={catalog.map((v) => ({
                                    value: v,
                                    label: v,
                                  }))}
                                  onChange={(v) =>
                                    section("openai", { model: v })
                                  }
                                />
                              )}
                            </div>
                          </Field>
                        </div>
                        <Collapsible title={t("ocr.advanced")}>
                          <Field label={t("ocr.instructions")}>
                            <Textarea
                              aria-label={t("ocr.instructions")}
                              value={config.openai.instructions}
                              onChange={(e) =>
                                section("openai", {
                                  instructions: e.target.value,
                                })
                              }
                            />
                          </Field>
                          {numeric(
                            "ocr.max_tokens",
                            config.openai.max_tokens,
                            (v) => section("openai", { max_tokens: v }),
                            128,
                            131072,
                          )}
                        </Collapsible>
                      </div>
                    )}
                    {config.provider === "baidu" && (
                      <div className="ocr-fields ocr-provider-config">
                        {credential("baidu", "api_key", "API Key", true)}
                        {credential("baidu", "secret_key", "Secret Key", true)}
                      </div>
                    )}
                    {config.provider === "tencent" && (
                      <div className="ocr-fields ocr-provider-config">
                        {credential("tencent", "secret_id", "SecretId", true)}
                        {credential("tencent", "secret_key", "SecretKey", true)}
                        {credential("tencent", "region", t("ocr.region"))}
                      </div>
                    )}
                    {(config.provider === "local" ||
                      config.provider === "openai") &&
                      modelResources}
                    <div className="ocr-translation-summary">
                      <div>
                        <span className="muted">
                          {t("ocr.translation_service")}
                        </span>
                        <p>
                          <strong>
                            {data?.providers?.find(
                              (provider) =>
                                provider.id ===
                                data.settings.translation_engine,
                            )?.name ??
                              String(data?.settings.translation_engine ?? "")}
                          </strong>
                          <span>
                            {data?.settings.source_lang === "auto"
                              ? t("desktop.auto_detect")
                              : String(data?.settings.source_lang ?? "")}{" "}
                            → {String(data?.settings.target_lang ?? "")}
                          </span>
                        </p>
                      </div>
                      <Button
                        variant="ghost"
                        onClick={() => void services?.navigate("translation")}
                      >
                        {t("desktop.nav.translation")}
                        <ArrowUpRight size={16} aria-hidden="true" />
                      </Button>
                    </div>
                  </Group>
                </div>
              ),
            },
            {
              id: "test",
              label: t("ocr.tab.test"),
              content: (
                <>
                  <Collapsible title={t("ocr.tab.recognition")}>
                    {select(
                      "ocr.direction",
                      r.direction,
                      ["auto", "horizontal", "vertical"],
                      (v) => section("recognition", { direction: v }),
                      "ocr.direction.",
                    )}
                    {toggle("ocr.merge_lines", r.merge_lines, (v) =>
                      section("recognition", { merge_lines: v }),
                    )}
                    {r.merge_lines &&
                      numeric(
                        "ocr.merge_distance",
                        r.merge_distance,
                        (v) => section("recognition", { merge_distance: v }),
                        0,
                        5,
                        0.05,
                        t("ocr.merge_distance_hint"),
                      )}
                    {config.provider !== "openai" &&
                      numeric(
                        "ocr.confidence",
                        r.confidence,
                        (v) => section("recognition", { confidence: v }),
                        0,
                        1,
                        0.05,
                      )}
                    {(config.provider === "local" ||
                      config.provider === "openai") && (
                      <>
                        {numeric(
                          "ocr.box_threshold",
                          r.box_threshold,
                          (v) => section("recognition", { box_threshold: v }),
                          0,
                          1,
                          0.05,
                        )}
                        {numeric(
                          "ocr.unclip_ratio",
                          r.unclip_ratio,
                          (v) => section("recognition", { unclip_ratio: v }),
                          1,
                          5,
                          0.1,
                        )}
                      </>
                    )}
                  </Collapsible>
                  {imageControls}
                  <Collapsible title={t("ocr.text_rules")}>
                    <div className="ocr-text-settings">
                      <div className="ocr-section-heading">
                        <div>
                          <h3>{t("ocr.replacements")}</h3>
                          <p className="muted">{t("ocr.rules_hint")}</p>
                        </div>
                        <Button
                          onClick={() =>
                            section("text", {
                              rules: [
                                ...config.text.rules,
                                { enabled: true, source: "", replacement: "" },
                              ],
                            })
                          }
                        >
                          <Plus size={16} aria-hidden="true" />
                          {t("ocr.add_rule")}
                        </Button>
                      </div>
                      {config.text.rules.length === 0 ? (
                        <p className="ocr-rules-empty muted">
                          {t("ocr.rules_empty")}
                        </p>
                      ) : (
                        <div className="ocr-rule-list">
                          {config.text.rules.map((rule, index) => (
                            <div
                              className="ocr-rule"
                              key={index}
                              role="group"
                              aria-label={`${t("ocr.replacements")} ${index + 1}`}
                            >
                              <div className="ocr-rule-heading">
                                <span className="ocr-rule-index">
                                  {index + 1}
                                </span>
                                <label className="ocr-rule-toggle">
                                  <Switch
                                    label={t("ocr.rule_enabled")}
                                    checked={rule.enabled}
                                    onChange={(enabled) =>
                                      section("text", {
                                        rules: config.text.rules.map((v, i) =>
                                          i === index ? { ...v, enabled } : v,
                                        ),
                                      })
                                    }
                                  />
                                  <span>{t("ocr.rule_enabled")}</span>
                                </label>
                                <div className="actions">
                                  <IconButton
                                    label={t("ocr.move_up")}
                                    disabled={index === 0}
                                    onClick={() => {
                                      const rows = [...config.text.rules];
                                      [rows[index - 1], rows[index]] = [
                                        rows[index],
                                        rows[index - 1],
                                      ];
                                      section("text", { rules: rows });
                                    }}
                                  >
                                    <ArrowUp size={16} aria-hidden="true" />
                                  </IconButton>
                                  <IconButton
                                    label={t("ocr.move_down")}
                                    disabled={
                                      index === config.text.rules.length - 1
                                    }
                                    onClick={() => {
                                      const rows = [...config.text.rules];
                                      [rows[index + 1], rows[index]] = [
                                        rows[index],
                                        rows[index + 1],
                                      ];
                                      section("text", { rules: rows });
                                    }}
                                  >
                                    <ArrowDown size={16} aria-hidden="true" />
                                  </IconButton>
                                  <IconButton
                                    label={t("sdk.remove")}
                                    onClick={() =>
                                      section("text", {
                                        rules: config.text.rules.filter(
                                          (_, i) => i !== index,
                                        ),
                                      })
                                    }
                                  >
                                    <Trash2 size={16} aria-hidden="true" />
                                  </IconButton>
                                </div>
                              </div>
                              <div className="ocr-rule-fields">
                                <Field label={t("ocr.rule_source")} wide>
                                  <Input
                                    aria-label={t("ocr.rule_source")}
                                    value={rule.source}
                                    onChange={(e) =>
                                      section("text", {
                                        rules: config.text.rules.map((v, i) =>
                                          i === index
                                            ? { ...v, source: e.target.value }
                                            : v,
                                        ),
                                      })
                                    }
                                  />
                                </Field>
                                <ArrowRight
                                  className="ocr-rule-arrow"
                                  size={18}
                                  aria-hidden="true"
                                />
                                <Field label={t("ocr.rule_replacement")} wide>
                                  <Input
                                    aria-label={t("ocr.rule_replacement")}
                                    value={rule.replacement}
                                    onChange={(e) =>
                                      section("text", {
                                        rules: config.text.rules.map((v, i) =>
                                          i === index
                                            ? {
                                                ...v,
                                                replacement: e.target.value,
                                              }
                                            : v,
                                        ),
                                      })
                                    }
                                  />
                                </Field>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="ocr-text-filters">
                        <Field
                          label={t("ocr.ignore")}
                          hint={t("ocr.ignore_hint")}
                          wide
                        >
                          <Textarea
                            aria-label={t("ocr.ignore")}
                            rows={3}
                            value={config.text.ignore.join("\n")}
                            onChange={(e) =>
                              section("text", {
                                ignore: e.target.value.split("\n"),
                              })
                            }
                          />
                        </Field>
                        <div className="ocr-min-length">
                          {numeric(
                            "ocr.min_length",
                            config.text.min_length,
                            (v) => section("text", { min_length: v }),
                            1,
                            10000,
                            1,
                            t("ocr.min_length_hint"),
                          )}
                        </div>
                      </div>
                    </div>
                  </Collapsible>
                  <Group
                    title={t("ocr.tab.test")}
                    description={t("ocr.test_hint")}
                    actions={
                      p?.blocks.length ? (
                        <Button
                          variant="ghost"
                          onClick={() =>
                            void runPreview(
                              () =>
                                navigator.clipboard.writeText(
                                  p.blocks
                                    .map(
                                      (b) =>
                                        b.source +
                                        (b.translation
                                          ? "\n" + b.translation
                                          : ""),
                                    )
                                    .join("\n\n"),
                                ),
                              false,
                            )
                          }
                        >
                          <Copy size={16} aria-hidden="true" />
                          {t("ocr.copy_results")}
                        </Button>
                      ) : undefined
                    }
                  >
                    <div className="ocr-test">
                      <div className="ocr-test-toolbar">
                        <div className="actions">
                          <Button
                            disabled={Boolean(busy.input)}
                            onClick={() =>
                              void runInput(() =>
                                call("ocr.preview.input", {
                                  source: "capture",
                                }),
                              )
                            }
                          >
                            <Camera size={16} aria-hidden="true" />
                            {t("ocr.capture")}
                          </Button>
                          <Button
                            disabled={Boolean(busy.input)}
                            onClick={() =>
                              void runInput(() =>
                                call("ocr.preview.input", { source: "file" }),
                              )
                            }
                          >
                            <ImagePlus size={16} aria-hidden="true" />
                            {t("ocr.load_image")}
                          </Button>
                        </div>
                        <div className="actions">
                          <Button
                            variant="primary"
                            disabled={
                              Boolean(busy.preview) ||
                              !p?.width ||
                              p.busy ||
                              p.capturing
                            }
                            onClick={() =>
                              void runPreview(() =>
                                call("ocr.preview.recognize"),
                              )
                            }
                          >
                            {p?.busy && p.stage === "recognition" ? (
                              <Loader2
                                size={16}
                                className="spin"
                                aria-hidden="true"
                              />
                            ) : (
                              <ScanText size={16} aria-hidden="true" />
                            )}
                            {t("ocr.test_recognize")}
                          </Button>
                          <Button
                            disabled={
                              Boolean(busy.preview) ||
                              !p?.blocks.length ||
                              p.busy ||
                              p.stale
                            }
                            onClick={() =>
                              void runPreview(() =>
                                call("ocr.preview.translate"),
                              )
                            }
                          >
                            {p?.busy && p.stage === "translation" ? (
                              <Loader2
                                size={16}
                                className="spin"
                                aria-hidden="true"
                              />
                            ) : (
                              <Languages size={16} aria-hidden="true" />
                            )}
                            {t("ocr.test_translate")}
                          </Button>
                        </div>
                        <div className="actions ocr-test-secondary">
                          {(p?.busy || p?.capturing) && (
                            <Button
                              onClick={() =>
                                void runPreview(
                                  () => call("ocr.preview.cancel"),
                                  false,
                                )
                              }
                            >
                              {t("common.cancel")}
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            onClick={() =>
                              void runPreview(
                                () => call("ocr.preview.clear"),
                                false,
                              )
                            }
                          >
                            <Trash2 size={16} aria-hidden="true" />
                            {t("ocr.clear_test")}
                          </Button>
                        </div>
                      </div>
                      {p?.stale && (
                        <p className="muted">{t("ocr.preview_stale")}</p>
                      )}
                      {p?.error && <ErrorState message={p.error} />}
                      {preview.error && (
                        <ErrorState message={String(preview.error)} />
                      )}
                      {previewImages.error && (
                        <ErrorState message={String(previewImages.error)} />
                      )}
                      {p && p.width > 0 && (
                        <>
                          <div className="ocr-test-status" role="status">
                            <span className="ocr-test-stage">
                              {t("ocr.stage." + p.stage)}
                            </span>
                            <span>
                              {p.width} × {p.height}
                            </span>
                            <span>{p.elapsed_ms} ms</span>
                            {p.image_difference !== null && (
                              <span>
                                {t("ocr.image_difference")}:{" "}
                                {p.image_difference.toFixed(1)}%
                              </span>
                            )}
                            {p.text_similarity !== null && (
                              <span>
                                {t("ocr.text_similarity")}:{" "}
                                {p.text_similarity.toFixed(1)}
                              </span>
                            )}
                          </div>
                          <div className="ocr-previews">
                            <figure>
                              <figcaption>{t("ocr.original_image")}</figcaption>
                              <div className="ocr-preview-frame">
                                <div className="ocr-image">
                                  <img
                                    src={p.original}
                                    alt={t("ocr.original_image")}
                                  />
                                  <svg
                                    viewBox={`0 0 ${p.width} ${p.height}`}
                                    aria-label={t("ocr.boxes")}
                                  >
                                    {p.raw.map((b) => (
                                      <g key={b.id}>
                                        <polygon
                                          points={b.polygon
                                            .map((point) => point.join(","))
                                            .join(" ")}
                                        />
                                        <text
                                          x={b.polygon[0][0]}
                                          y={Math.max(14, b.polygon[0][1])}
                                        >
                                          {b.order + 1}
                                        </text>
                                      </g>
                                    ))}
                                  </svg>
                                </div>
                              </div>
                            </figure>
                            <figure>
                              <figcaption>
                                {t("ocr.processed_image")}
                              </figcaption>
                              <div className="ocr-preview-frame">
                                <img
                                  src={p.processed}
                                  alt={t("ocr.processed_image")}
                                />
                              </div>
                            </figure>
                          </div>
                          <div className="ocr-test-results">
                            <Field label={t("ocr.raw_text")} wide>
                              <Textarea
                                aria-label={t("ocr.raw_text")}
                                readOnly
                                rows={3}
                                value={rawText}
                              />
                            </Field>
                            <div className="ocr-text-comparison">
                              <Field label={t("ocr.corrected_text")} wide>
                                <Textarea
                                  aria-label={t("ocr.corrected_text")}
                                  readOnly
                                  rows={5}
                                  value={correctedText}
                                />
                              </Field>
                              <Field label={t("sdk.translation")} wide>
                                <Textarea
                                  aria-label={t("sdk.translation")}
                                  readOnly
                                  rows={5}
                                  value={translatedText}
                                />
                              </Field>
                            </div>
                          </div>
                        </>
                      )}
                    </div>
                  </Group>
                </>
              ),
            },
          ]}
        />
      </div>
    </div>
  );
}
