import { useId, useRef, useState } from "react";
import { MessageSquarePlus, ArrowUpRight } from "lucide-react";
import { native } from "../api";
import { DISCORD_URL } from "../links";
import { useText } from "../state";
import {
  Button,
  Dialog,
  ErrorState,
  Field,
  IconButton,
  Input,
  Textarea,
} from "../ui";

const ISSUE_URL = "https://github.com/liuyuan-wen/RenpyLens/issues/new";
// Keep URLs within the limits of external URL handlers. Longer reports are pasted.
const MAX_ISSUE_URL_LENGTH = 1800;
const PLATFORM_NAMES: Record<string, string> = {
  windows: "Windows",
  macos: "macOS",
  linux: "Linux",
};

export function FeedbackButton({
  version,
  platform,
  locale,
}: {
  version: string;
  platform: string;
  locale: string;
}) {
  const t = useText();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const opening = useRef(false);
  const formId = useId();
  const environment = `RenpyLens ${version} · ${PLATFORM_NAMES[platform] || platform}`;
  const body = `${content.trim()}\n\n---\n${environment}\nUI language: ${locale}`;
  const url = `${ISSUE_URL}?${new URLSearchParams({ title: title.trim(), body })}`;
  const copyRequired = url.length > MAX_ISSUE_URL_LENGTH;
  const submit = async () => {
    if (opening.current || !title.trim() || !content.trim()) return;
    opening.current = true;
    setBusy(true);
    setError("");
    try {
      if (copyRequired) await navigator.clipboard.writeText(body);
      await native.open(
        copyRequired
          ? `${ISSUE_URL}?${new URLSearchParams({ title: title.trim() })}`
          : url,
      );
      setOpen(false);
    } catch (err) {
      setError(String(err));
    } finally {
      opening.current = false;
      setBusy(false);
    }
  };
  return (
    <>
      <IconButton
        className="window-button"
        label={t("feedback.title")}
        onClick={() => setOpen(true)}
      >
        <MessageSquarePlus size={15} strokeWidth={1.5} />
      </IconButton>
      <Dialog
        open={open}
        onOpenChange={(value) => {
          if (!busy) setOpen(value);
        }}
        title={t("feedback.title")}
        description={t("feedback.github_notice")}
        initialFocus={input}
        footer={
          <>
            <Button disabled={busy} onClick={() => setOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              type="submit"
              form={formId}
              variant="primary"
              disabled={busy || !title.trim() || !content.trim()}
              aria-busy={busy}
            >
              {t(
                copyRequired
                  ? "feedback.copy_and_open"
                  : "feedback.open_github",
              )}
              <ArrowUpRight size={14} />
            </Button>
          </>
        }
      >
        <p className="feedback-community">
          {locale === "zh_CN" ? (
            t("feedback.qq", { group: "1058127921" })
          ) : (
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() => {
                setError("");
                void native
                  .open(DISCORD_URL)
                  .catch((err) => setError(String(err)));
              }}
            >
              {t("feedback.discord")}
              <ArrowUpRight size={13} />
            </Button>
          )}
        </p>
        <form
          id={formId}
          className="feedback-form"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <Field wide label={t("feedback.subject")}>
            <Input
              ref={input}
              value={title}
              maxLength={120}
              disabled={busy}
              onChange={(event) => setTitle(event.target.value)}
            />
          </Field>
          <Field wide label={t("feedback.content")}>
            <Textarea
              value={content}
              disabled={busy}
              onChange={(event) => setContent(event.target.value)}
            />
          </Field>
          <p className="muted feedback-environment">{environment}</p>
          {copyRequired && (
            <p className="feedback-paste-hint">{t("feedback.paste_hint")}</p>
          )}
          {error && <ErrorState message={error} />}
        </form>
      </Dialog>
    </>
  );
}
