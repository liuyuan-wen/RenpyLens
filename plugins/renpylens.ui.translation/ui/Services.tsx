import { PluginActions, PluginSections } from "../../../desktop/src/features/plugin-contributions";
import { useCallback, useEffect, useRef, useState } from "react";
import { capabilityProvider, translationProviderAvailable } from '../../../desktop/src/features/availability';
import { Plus, Trash2, ListFilter } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useApplication, useSettings, useText, useDailyQuota, dailyQuotaKey } from "../../../desktop/src/state";
import { DailyQuotaNotice } from "../../../desktop/src/components/DailyQuotaNotice";
import { call, native } from "../../../desktop/src/api";
import { MembershipLinks } from "../../../desktop/src/components/MembershipLinks";
import { membershipTierName } from "../../../desktop/src/features/membership";
import {
  PageHeader,
  Group,
  Button,
  Field,
  Input,
  Select,
  Dialog,
  Menu,
  Empty,
} from "../../../desktop/src/ui";
import { ModelSetting, Setting, Password, FetchModelsButton } from "../../../desktop/src/forms";
import type { InitialState, Provider, Settings } from "../../../desktop/src/domain";
import type { BuiltinKeyInfo } from "../../../packages/protocol";
import { serviceProviders } from "../../../desktop/src/providers";
import { ModelConnectionTest } from "../../../desktop/src/components/ModelConnectionTest";

type NewService = { name: string; url: string; api_key: string; model: string };

function isExpired(expiry: string) {
  // The legacy endpoint returns UTC dates without a time. Do not mark the
  // entire expiry day as expired when its exact deadline is unknown.
  const time = Date.parse(expiry);
  return (
    Number.isFinite(time) &&
    Date.now() >= time + (/^\d{4}-\d{2}-\d{2}$/.test(expiry) ? 86_400_000 : 0)
  );
}

export default function Services({
  navigate,
  section,
  provider: requestedProvider,
}: {
  navigate: (page: string) => void;
  section?: string;
  provider?: string;
}) {
  const { data, refetch } = useApplication(),
    t = useText(),
    { patch, flush, drafts, error: settingsError } = useSettings(),
    query = useQueryClient();
  const builtinProvider=capabilityProvider(data,'builtin.channel');
  const dailyQuota=useDailyQuota();
  const [quotaRetrying,setQuotaRetrying]=useState(false);
  async function retryQuota() {
    if (quotaRetrying)return;
    setQuotaRetrying(true);
    try {query.setQueryData(dailyQuotaKey,await call("translation.daily_quota.retry"));}
    catch(error) {setError(String(error));}
    finally {setQuotaRetrying(false);void dailyQuota.refetch();}
  }
  const builtinReady=!!builtinProvider;
  const generation=`${builtinProvider?.plugin_id ?? ''}:${builtinProvider?.generation ?? ''}`;
  const currentGeneration=useRef(generation);currentGeneration.current=generation;
  useEffect(()=>()=>{void query.cancelQueries({queryKey:['builtin-key-info']});},[generation,query]);
  useEffect(()=>{
    if (!section && !requestedProvider) return;
    const frame=requestAnimationFrame(()=>{
      const target=document.getElementById(requestedProvider ? `service:${requestedProvider}` : section!);
      target?.focus();target?.scrollIntoView?.({block:'start'});
    });
    return ()=>cancelAnimationFrame(frame);
  },[section,requestedProvider,builtinReady,data?.settings.hidden_translation_services]);
  const [tests, setTests] = useState<Record<string, string>>({});
  const [deleting, setDeleting] = useState<Provider | null>(null);
  const [adding, setAdding] = useState<NewService | null>(null);
  const [addingModels, setAddingModels] = useState<string[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [expiryRefreshing, setExpiryRefreshing] = useState(false);
  const [claiming, setClaiming] = useState(false);
  const [trialStatus, setTrialStatus] = useState("");
  const [infoError, setInfoError] = useState<{ key: string; message: string }>();
  const [hiddenDraft, setHiddenDraft] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const [invalid, setInvalid] = useState<Record<string, string>>({});
  const nameInput = useRef<HTMLInputElement>(null);
  const hiddenTarget = useRef<string[] | null>(null);
  const hiddenWrite = useRef<Promise<void> | null>(null);
  const builtinKey = String(
    drafts.builtin_api_key ?? data?.settings.builtin_api_key ?? "",
  ).trim();
  const savedKey = String(data?.settings.builtin_api_key || "").trim();
  const savedInfo = builtinKey === savedKey
    ? data?.settings.builtin_key_info as Partial<BuiltinKeyInfo> | undefined
    : undefined;
  const savedTrial = data?.settings.builtin_plus_trial_info as Partial<BuiltinKeyInfo> | undefined;
  const infoQueryKey = ["builtin-key-info", builtinKey, generation];
  const queryKeyInfo = useCallback(async () => {
    const result = await call("translation.key_info");
    if (currentGeneration.current === generation) await refetch();
    return result;
  }, [generation, refetch]);
  // Check legacy keys and renew cached membership leases before labelling them.
  const infoCheck = useQuery({
    queryKey: infoQueryKey,
    enabled: Boolean(builtinReady && !claiming && !expiryRefreshing && builtinKey === savedKey &&
      (savedTrial?.state || builtinKey && (!savedInfo?.state || isExpired(savedInfo.expires_at || "")))),
    retry: false,
    staleTime: Infinity,
    queryFn: queryKeyInfo,
  });
  const keyInfo = builtinKey === savedKey && infoCheck.data?.state ? infoCheck.data : savedInfo;
  const checking = expiryRefreshing || infoCheck.isFetching;
  const builtinExpired = Boolean(!checking && keyInfo?.state === "expired");
  const expiresAt = keyInfo?.state === "active" ? keyInfo.expires_at : null;
  useEffect(() => {
    if (!builtinReady || !expiresAt || builtinKey !== savedKey || claiming || expiryRefreshing) return;
    const expires = Date.parse(expiresAt) + (/^\d{4}-\d{2}-\d{2}$/.test(expiresAt) ? 86_400_000 : 0);
    const wait = expires - Date.now();
    if (!Number.isFinite(wait) || wait <= 0 || wait > 2_147_483_647) return;
    const timer = setTimeout(() => {
      void query.fetchQuery({ queryKey: ["builtin-key-info", builtinKey, generation],
        queryFn: queryKeyInfo, staleTime: 0, retry: false }).catch(() => {});
    }, wait);
    return () => clearTimeout(timer);
  }, [builtinReady, expiresAt, builtinKey, savedKey, claiming, expiryRefreshing, generation, query, queryKeyInfo]);
  if (!data) return null;
  const refreshError = infoError?.key === builtinKey ? infoError.message :
    infoCheck.error ? String(infoCheck.error) : "";
  const keyStateError = (builtinKey || keyInfo?.is_plus_trial) && ["invalid", "blocked", "expired"].includes(keyInfo?.state || "")
    ? keyInfo?.state === "expired" && keyInfo.using_free ? t("membership.expired_using_free")
      : t(`membership.key_${keyInfo!.state}`) : "";
  const tierLabel = keyInfo?.is_plus_trial ? t("membership.plus_trial_label") :
    keyInfo?.plan && keyInfo.plan !== "unknown" ? membershipTierName(keyInfo.plan, t) : t("membership.unknown_tier");
  const expiryLabel = keyStateError || (!builtinKey && !keyInfo?.is_plus_trial ? t("membership.free") : (
    keyInfo?.state === "active" ? `${tierLabel} · ${keyInfo.expires_at
      ? new Date(keyInfo.expires_at).toLocaleString()
      : t("status.no_expiry")}` : "—"));
  const paidActive = Boolean(builtinKey && keyInfo?.state === "active" &&
    keyInfo.plan !== "free" && !keyInfo.is_plus_trial);
  const providers = serviceProviders(data.providers, data.settings);
  const visible = serviceProviders(data.providers,data.settings).filter(provider=>
    (requestedProvider===provider.id || !data.settings.hidden_translation_services?.includes(provider.id)) && translationProviderAvailable(data,provider));
  const hidden = hiddenDraft ?? data.settings.hidden_translation_services ?? [];
  const channels =
    drafts.custom_openai_channels ?? data.settings.custom_openai_channels;
  const custom = Array.isArray(channels)
    ? (channels as Record<string, string>[])
    : [];
  const updateCustom = (id: string, key: string, value: string) =>
    patch(
      "custom_openai_channels",
      custom.map((row) => (row.id === id ? { ...row, [key]: value } : row)),
    );
  const saveServices = async (
    fields: (settings: Settings) => Record<string, unknown>,
  ) => {
    setSaving(true);
    setError("");
    try {
      if (!(await flush())) return false;
      const current = query.getQueryData<InitialState>([
        "application",
      ])!.settings;
      const result = await call("settings.patch", {
        fields: fields(current),
      });
      query.setQueryData<InitialState>(["application"], (old) =>
        old ? { ...old, settings: result.values } : old,
      );
      await refetch();
      return true;
    } catch (err) {
      setError(String(err));
      return false;
    } finally {
      setSaving(false);
    }
  };
  const saveVisibleServices = (next: string[]) => {
    hiddenTarget.current = next;
    setHiddenDraft(next);
    if (hiddenWrite.current) return;
    hiddenWrite.current = (async () => {
      while (hiddenTarget.current) {
        const target = hiddenTarget.current;
        hiddenTarget.current = null;
        setError("");
        if (!(await flush())) {
          hiddenTarget.current = null;
          break;
        }
        try {
          const result = await call("settings.patch", {
            fields: { hidden_translation_services: target },
          });
          query.setQueryData<InitialState>(["application"], (old) =>
            old ? { ...old, settings: result.values } : old,
          );
        } catch (err) {
          setError(String(err));
        }
      }
    })().finally(() => {
      hiddenWrite.current = null;
      setHiddenDraft(null);
    });
  };
  const addService = async () => {
    if (!adding || saving) return;
    const service = Object.fromEntries(
      Object.entries(adding).map(([key, value]) => [key, value.trim()]),
    ) as NewService;
    const errors: Record<string, string> = {};
    if (
      !service.name ||
      providers.some(
        (provider) =>
          provider.name.toLocaleLowerCase() ===
          service.name.toLocaleLowerCase(),
      )
    )
      errors.name = t("settings.channel_name_invalid");
    try {
      const url = new URL(service.url);
      if (!["http:", "https:"].includes(url.protocol) || !url.hostname)
        throw new Error();
    } catch {
      errors.url = t("settings.channel_url_invalid", { name: service.name });
    }
    if (!service.model) errors.model = t("desktop.service_model_required");
    setInvalid(errors);
    if (Object.keys(errors).length) return;
    const channel = { ...service, id: `channel-${crypto.randomUUID()}` };
    if (
      await saveServices((settings) => ({
        custom_openai_channels: [
          ...(settings.custom_openai_channels as NewService[]),
          channel,
        ],
        ...(addingModels
          ? {
              provider_models: {
                ...settings.provider_models,
                [channel.id]: addingModels,
              },
            }
          : {}),
      }))
    )
      setAdding(null);
  };
  const refreshExpiry = async (claimedKey?: string) => {
    const afterClaim = claimedKey !== undefined;
    if (!builtinReady || (!afterClaim && (checking || claiming))) return;
    setExpiryRefreshing(true);
    setInfoError(undefined);
    const requestedKey = claimedKey ?? builtinKey;
    try {
      if (!afterClaim && !(await flush())) {
        setInfoError({ key: requestedKey, message: settingsError || t("membership.refresh_error") });
        return;
      }
      const result = await call("translation.key_info");
      if (currentGeneration.current !== generation) return;
      query.setQueryData(["builtin-key-info", requestedKey, generation], result);
      await refetch();
    } catch (error) {
      setInfoError({ key: requestedKey, message: String(error) });
    } finally {
      setExpiryRefreshing(false);
    }
  };
  const claimPlus = async () => {
    if (!builtinReady || claiming || checking || paidActive) return;
    setClaiming(true);
    setTrialStatus("");
    let requestedKey = builtinKey;
    try {
      if (!(await flush())) {
        setTrialStatus("failed");
        return;
      }
      const result = await call("translation.plus_trial");
      if (result.status === "success" && currentGeneration.current === generation) {
        const { data: saved } = await refetch();
        requestedKey = String(saved?.settings.builtin_api_key ?? builtinKey).trim();
      }
      if (currentGeneration.current === generation) setTrialStatus(result.status);
    } catch {
      if (currentGeneration.current === generation) setTrialStatus("failed");
    } finally {
      if (currentGeneration.current === generation) await refreshExpiry(requestedKey);
      setClaiming(false);
    }
  };
  const openMembershipLink = (url: string) => {
    setError("");
    void native.open(url).catch((error) => setError(String(error)));
  };
  const providerForm = (provider: Provider) =>
    provider.protocol === "plugin" ? (
      <Group
        key={provider.id}
        title={provider.name}
        actions={
          <Button onClick={() => navigate("plugins")}>
            {t("desktop.nav.plugins")}
          </Button>
        }
      >
        {null}
      </Group>
    ) : (
      <Group
        key={provider.id}
        title={provider.name}
        actions={
          <div className="actions">
            {tests[provider.id] && (
              <span className="muted service-test-status" role="status">
                {tests[provider.id]}
              </span>
            )}
            <ModelConnectionTest provider={provider} />
            {custom.some((row) => row.id === provider.id) && (
              <Button variant="danger" onClick={() => setDeleting(provider)}>
                <Trash2 size={14} />
                {t("workbench.delete_confirm")}
              </Button>
            )}
          </div>
        }
      >
        {provider.id === "builtin" && (
          <>
            <DailyQuotaNotice state={dailyQuota.data}>
              <div className="actions">
                <Button onClick={()=>{
                  const target=document.getElementById("daily-quota-membership");
                  target?.scrollIntoView?.({block:"center"});target?.focus();
                }}>{t("rate.daily_quota_upgrade")}</Button>
                <Button onClick={()=>{
                  setError("");setInvalid({});setAddingModels(null);
                  setAdding({name:"",url:"https://api.openai.com",api_key:"",model:"gpt-4o-mini"});
                }}>{t("rate.daily_quota_own_api")}</Button>
                <Button disabled={quotaRetrying || dailyQuota.data?.checking} onClick={()=>void retryQuota()}>
                  {quotaRetrying || dailyQuota.data?.checking ? t("status.refreshing") : t("rate.daily_quota_retry")}
                </Button>
              </div>
            </DailyQuotaNotice>
            <Field label={t("desktop.node")}>
              <Select
                label={t("desktop.node")}
                value={String(drafts.builtin_url ?? data.settings.builtin_url)}
                options={(
                  data.settings.builtin_nodes as Array<{
                    name: string;
                    url: string;
                  }>
                ).map((node) => ({
                  label: node.name === "中国大陆节点" ? t("node.china_mainland")
                    : node.name === "全球节点" ? t("node.global") : node.name,
                  value: node.url,
                }))}
                onChange={(value) => patch("builtin_url", value, true)}
              />
            </Field>
            <div className="field service-membership-field" id="daily-quota-membership" tabIndex={-1}>
              <div className="field-label">
                <span>{t("membership.get_api")}</span>
                {trialStatus && (
                  <span role="status" className="service-test-status"
                    data-state={trialStatus === "success" ? "success" : "error"}
                    title={t(`membership.plus_trial_${trialStatus}`)}>
                    {t(`membership.plus_trial_${trialStatus}`)}
                  </span>
                )}
              </div>
              <div className="field-control">
                <MembershipLinks onOpen={openMembershipLink} highlight={builtinExpired || Boolean(dailyQuota.data?.blocked)}>
                  <Button disabled={claiming || checking || paidActive} onClick={() => void claimPlus()}>
                    {claiming ? t("membership.plus_trial_pending") : t("membership.plus_trial")}
                  </Button>
                </MembershipLinks>
              </div>
            </div>
          </>
        )}
        {custom.some((row) => row.id === provider.id) ? (
          <>
            {["name", "url", "api_key"].map((key) => (
              <Field
                key={key}
                label={
                  key === "api_key"
                    ? "API Key"
                    : key === "url"
                      ? "API URL"
                      : t("common.name")
                }
              >
                {key === "api_key" ? (
                  <Password
                    label="API Key"
                    value={
                      custom.find((row) => row.id === provider.id)?.[key] || ""
                    }
                    onChange={(value) => updateCustom(provider.id, key, value)}
                  />
                ) : (
                  <Input
                    aria-label={key}
                    value={
                      custom.find((row) => row.id === provider.id)?.[key] || ""
                    }
                    onChange={(e) =>
                      updateCustom(provider.id, key, e.target.value)
                    }
                  />
                )}
              </Field>
            ))}
          </>
        ) : (
          <>
            {provider.id !== "builtin" && (
              <Setting field={`${provider.id}_url`} label="API URL" />
            )}
            {provider.id === "builtin" ? (
              <Field
                label={t("membership.subscription_key")}
                error={"builtin_api_key" in drafts ? settingsError : undefined}
              >
                <Password
                  label={t("membership.subscription_key")}
                  value={String(
                    drafts.builtin_api_key ??
                      data.settings.builtin_api_key ??
                      "",
                  )}
                  onChange={(value) => patch("builtin_api_key", value)}
                  placeholder={t("membership.key_placeholder")}
                />
              </Field>
            ) : (
              <Setting
                field={`${provider.id}_api_key`}
                label="API Key"
                type="password"
                placeholder={t(
                  provider.id === "anthropic"
                    ? "settings.enter_x_api_key"
                    : "settings.enter_api_key",
                )}
              />
            )}
          </>
        )}
        {provider.id === "builtin" && (
          <div className="field service-expiry-field">
            <div className="field-label">{t("membership.key_info")}</div>
            <div className="field-control">
              <Button
                disabled={checking || claiming}
                onClick={() => void refreshExpiry()}
              >
                {t("main.refresh_expiry")}
              </Button>
              <span className="service-test-status" data-state={refreshError || keyStateError ? "error" : undefined}
                title={refreshError || undefined} aria-live="polite">
                {checking ? t("status.refreshing") : refreshError ? t("membership.refresh_error") : expiryLabel}
              </span>
            </div>
          </div>
        )}
        <ModelSetting provider={provider} />
      </Group>
    );
  return (
    <div className="page-scroll">
      <PageHeader
        title={t("desktop.nav.services")}
        actions={
          <>
            <Menu
              label={t("desktop.visible_services")}
              icon={<ListFilter size={14} />}
              disabled={saving}
              items={providers.map((provider) => ({
                id: provider.id,
                label: provider.name,
                checked: !hidden.includes(provider.id),
                disabled: saving,
                onSelect: () =>
                  saveVisibleServices(
                    hidden.includes(provider.id)
                      ? hidden.filter((id) => id !== provider.id)
                      : [...hidden, provider.id],
                  ),
              }))}
            />
            <Button
              disabled={saving}
              onClick={() => {
                setError("");
                setInvalid({});
                setAddingModels(null);
                setAdding({
                  name: "",
                  url: "https://api.openai.com",
                  api_key: "",
                  model: "gpt-4o-mini",
                });
              }}
            >
              <Plus size={14} />
              {t("desktop.add_custom_service")}
            </Button>
          </>
        }
      />
      {(error || settingsError) && !adding && (
        <p role="alert" className="error-text">
          {error || settingsError}
        </p>
      )}
      {data.providers.filter(provider=>provider.id===data.settings.translation_engine && !translationProviderAvailable(data,provider)).map(provider=><div key={provider.id} id={`service:${provider.id}`} tabIndex={-1}>
        <Group title={provider.name}><p role="status">{t('plugins.unavailable',{name:provider.name})}</p><Button onClick={()=>navigate('plugins')}>{t('desktop.nav.plugins')}</Button></Group>
      </div>)}
      {visible.map(provider=><div key={provider.id} id={`service:${provider.id}`} tabIndex={-1}>{providerForm(provider)}</div>)}
      {!visible.length && <Empty title={t("desktop.no_services_visible")} />}
      <div className="actions"><PluginActions placement="translation.services" /></div>
      <PluginSections placement="translation.services" />
      <Dialog
        open={Boolean(adding)}
        onOpenChange={(open) => {
          if (!open && !saving) setAdding(null);
        }}
        title={t("desktop.add_custom_service")}
        initialFocus={nameInput}
      >
        {adding && (
          <form
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              void addService();
            }}
          >
            {(["name", "url", "api_key", "model"] as const).map((key) => (
              <Field
                key={key}
                label={
                  key === "name"
                    ? t("common.name")
                    : key === "model"
                      ? t("main.model")
                      : key === "url"
                        ? "API URL"
                        : "API Key"
                }
                error={invalid[key]}
              >
                {key === "api_key" ? (
                  <Password
                    label="API Key"
                    disabled={saving}
                    value={adding.api_key}
                    onChange={(value) =>
                      setAdding({ ...adding, api_key: value })
                    }
                  />
                ) : key === "model" ? (
                  <div className="model-control">
                    {addingModels ? (
                      <Select
                        label={t("main.model")}
                        value={adding.model}
                        disabled={saving}
                        options={[
                          ...new Set(
                            [...addingModels, adding.model].filter(Boolean),
                          ),
                        ].map((model) => ({ value: model, label: model }))}
                        onChange={(model) => setAdding({ ...adding, model })}
                      />
                    ) : (
                      <Input
                        disabled={saving}
                        value={adding.model}
                        onChange={(event) => {
                          setAdding({ ...adding, model: event.target.value });
                          setInvalid((old) => ({ ...old, model: "" }));
                        }}
                      />
                    )}
                    <FetchModelsButton
                      providerId="custom"
                      fields={{ url: adding.url, api_key: adding.api_key }}
                      onModels={async (models) => setAddingModels(models)}
                    />
                  </div>
                ) : (
                  <Input
                    ref={key === "name" ? nameInput : undefined}
                    disabled={saving}
                    value={adding[key]}
                    onChange={(event) => {
                      setAdding({ ...adding, [key]: event.target.value });
                      setInvalid((old) => ({ ...old, [key]: "" }));
                    }}
                  />
                )}
              </Field>
            ))}
            {(error || settingsError) && (
              <p role="alert" className="error-text">
                {error || settingsError}
              </p>
            )}
            <div className="dialog-footer">
              <Button disabled={saving} onClick={() => setAdding(null)}>
                {t("common.cancel")}
              </Button>
              <Button type="submit" variant="primary" disabled={saving}>
                {t("common.confirm")}
              </Button>
            </div>
          </form>
        )}
      </Dialog>
      <Dialog
        open={Boolean(deleting)}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={t("settings.channel_delete_title")}
        description={t("settings.channel_delete_confirm", {
          name: deleting?.name || "",
        })}
        footer={
          <>
            <Button onClick={() => setDeleting(null)}>
              {t("common.cancel")}
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                patch(
                  "custom_openai_channels",
                  custom.filter((row) => row.id !== deleting!.id),
                  true,
                );
                setDeleting(null);
              }}
            >
              {t("workbench.delete_confirm")}
            </Button>
          </>
        }
      >
        {null}
      </Dialog>
    </div>
  );
}
