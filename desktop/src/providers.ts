import type { Provider, Settings } from "./domain";

export function normalizeProviderModel(providerId: string, model: string) {
  return providerId === "builtin" && (model === "Qwen3-8B-FP8" || model === "Model 1") ? "模型1" : model;
}

export function selectedProviderModel(
  provider: Provider,
  settings: Settings | undefined,
  drafts: Record<string, unknown> = {},
) {
  const channels = (drafts.custom_openai_channels ??
    settings?.custom_openai_channels ??
    []) as Record<string, string>[];
  const custom = channels.find((item) => item.id === provider.id);
  const field = `${provider.id}_model`;
  const model = custom
    ? custom.model
    : String(drafts[field] ?? settings?.[field] ?? provider.model);
  return normalizeProviderModel(provider.id, model);
}

// Custom services always follow built-in and plugin services in creation order.
export function serviceProviders(providers: Provider[], settings: Settings) {
  const channels = (settings.custom_openai_channels ?? []) as { id: string }[];
  const customIds = new Set(channels.map((channel) => channel.id));
  return [
    ...providers.filter((provider) => !customIds.has(provider.id)),
    ...channels.flatMap((channel) =>
      providers.filter((provider) => provider.id === channel.id),
    ),
  ];
}

export function visibleServiceProviders(
  providers: Provider[],
  settings: Settings,
) {
  const hidden = new Set(settings.hidden_translation_services ?? []);
  return serviceProviders(providers, settings).filter(
    (provider) => !hidden.has(provider.id),
  );
}
