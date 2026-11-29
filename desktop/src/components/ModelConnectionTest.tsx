import { useState } from "react";
import { PlugZap } from "lucide-react";
import { call } from "../api";
import type { Provider } from "../domain";
import { selectedProviderModel } from "../providers";
import { useApplication, useSettings, useText } from "../state";
import { Button } from "../ui";
import { translationProviderAvailable } from '../features/availability';

export function ModelConnectionTest({ provider }: { provider?: Provider }) {
  const { data } = useApplication(),
    { drafts } = useSettings();
  const model = provider
    ? selectedProviderModel(provider, data?.settings, drafts)
    : "";
  if (provider && !translationProviderAvailable(data,provider)) return null;
  return (
    <ConnectionTest key={`${provider?.id}:${model}`} provider={provider} />
  );
}

function ConnectionTest({ provider }: { provider?: Provider }) {
  const { flush, error: settingsError } = useSettings(),
    t = useText();
  const [testing, setTesting] = useState(false);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const test = async () => {
    if (!provider) return;
    setTesting(true);
    setMessage("");
    setFailed(false);
    setSaveFailed(false);
    try {
      if (!(await flush())) {
        setSaveFailed(true);
        return;
      }
      const result = await call("translation.test", {
        provider_id: provider.id,
      });
      setMessage(`${t("desktop.test_ok")} · ${result.milliseconds} ms`);
    } catch (error) {
      setFailed(true);
      setMessage(error instanceof Error ? error.message : String(error));
    } finally {
      setTesting(false);
    }
  };
  const status = testing
    ? t("desktop.testing")
    : message || (saveFailed ? settingsError.replace(/^Error:\s*/, "") : "");
  const state = testing
    ? "pending"
    : failed || saveFailed
      ? "error"
      : "success";
  return (
    <div className="actions model-connection-test">
      {status && (
        <span
          className="service-test-status"
          data-state={state}
          role="status"
          title={status}
        >
          {status}
        </span>
      )}
      <Button
        title={t("desktop.test")}
        disabled={testing || !provider || provider.protocol === "plugin"}
        onClick={() => void test()}
      >
        <PlugZap size={14} />
        <span className="control-value">{t("desktop.test")}</span>
      </Button>
    </div>
  );
}
