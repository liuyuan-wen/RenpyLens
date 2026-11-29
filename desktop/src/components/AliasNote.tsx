import { useEffect, useRef, useState } from "react";
import { call } from "../api";
import { useText } from "../state";
import { Button, Dialog, Input, Textarea } from "../ui";

type Alias = { source: string; translation: string };

export function AliasNote({ game, character, alias, revision, writers, onSaved, onDirty, disabled, present = true }: {
  game: string; character: string; alias: Alias; revision?: string;
  writers: Map<symbol, () => Promise<boolean>>; onSaved: () => Promise<unknown>; disabled: boolean;
  onDirty: (dirty: boolean) => void;
  present?: boolean;
}) {
  const t = useText();
  const line = t("characters.alias_line", alias);
  const [draft, setDraft] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState(alias.source);
  const [translation, setTranslation] = useState(alias.translation);
  const [removing, setRemoving] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const base = useRef({ ...alias, revision });
  const pending = useRef<Array<(saved: boolean) => void>>([]);
  const key = useRef(Symbol());
  const dirty = draft !== null && draft !== line;
  useEffect(() => {
    // Unrelated note edits may advance the row revision while this alias draft
    // is open. Rebase only when the actual target mapping still matches.
    if (present && alias.source === base.current.source && alias.translation === base.current.translation)
      base.current.revision = revision;
  }, [alias.source, alias.translation, revision, present]);
  const finish = (saved: boolean) => {
    pending.current.splice(0).forEach(resolve => resolve(saved));
  };
  const show = () => {
    if (!dirty) return;
    const template = t("characters.alias_line", { source: "__SOURCE__", translation: "__TRANSLATION__" });
    const escape = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = escape(template).replace("__SOURCE__", "(.+?)").replace("__TRANSLATION__", "(.+?)");
    const parsed = new RegExp(`^${pattern}$`).exec(draft ?? "");
    setSource(parsed?.[1] ?? "");
    setTranslation(parsed?.[2] ?? "");
    setRemoving(draft?.trim() === "");
    setOpen(true);
  };
  const flush = useRef<() => Promise<boolean>>(async () => true);
  flush.current = () => {
    if (!dirty) return Promise.resolve(true);
    if (!open) show();
    return new Promise(resolve => pending.current.push(resolve));
  };
  useEffect(() => {
    writers.set(key.current, () => flush.current());
    return () => { writers.delete(key.current); finish(false); };
  }, [writers]);
  const revert = () => {
    setDraft(null); setOpen(false); setError(""); onDirty(false); finish(true);
  };
  const save = async () => {
    if (!removing && (!source.trim() || !translation.trim() || /[\r\n⟦⟧]/.test(source + translation))) {
      setError(t("characters.alias_required")); return;
    }
    setSaving(true); setError("");
    try {
      await call("characters.update", {
        game_id: game, character_id: character,
        ...((error ? revision : base.current.revision) !== undefined ? { expected_revision: error ? revision : base.current.revision } : {}),
        aliases: removing ? [] : [{ source: source.trim(), translation: translation.trim() }],
        aliases_manual: true,
        removed_aliases: removing || source.trim() !== base.current.source ? [base.current.source] : [],
      });
      await onSaved();
      setDraft(null); setOpen(false); onDirty(false); finish(true);
    } catch (error) {
      setError(String(error)); finish(false);
      try { await onSaved(); } catch (refreshError) { setError(`${error}\n${refreshError}`); }
    } finally { setSaving(false); }
  };
  return <>
    <Textarea aria-label={t("characters.alias_label", { source: alias.source })}
      value={draft ?? line} title={line} rows={3} style={{height:64,minHeight:64}} disabled={disabled || saving}
      onChange={event => {
        if (draft === null) base.current = { ...alias, revision };
        setDraft(event.target.value);
        onDirty(event.target.value !== line);
      }} onBlur={show} />
    <Dialog open={open} title={t("characters.alias_title")}
      description={t("characters.alias_description")}
      onOpenChange={value => { if (!saving) { setOpen(value); if (!value) finish(false); } }}
      footer={<>
        <Button disabled={saving} onClick={revert}>{t("characters.alias_revert")}</Button>
        <Button disabled={saving} onClick={() => void save()}>{t(removing ? "characters.alias_confirm_delete" : "characters.alias_confirm")}</Button>
      </>}>
      <label>{t("characters.alias_source")}<Input aria-label={t("characters.alias_source")}
        value={source} disabled={removing || saving} onChange={e => setSource(e.target.value)} /></label>
      <label>{t("characters.alias_translation")}<Input aria-label={t("characters.alias_translation")}
        value={translation} disabled={removing || saving} onChange={e => setTranslation(e.target.value)} /></label>
      <label><input type="checkbox" checked={removing} disabled={saving}
        onChange={e => setRemoving(e.target.checked)} /> {t("characters.alias_delete")}</label>
      {error && <p role="alert">{error}</p>}
    </Dialog>
  </>;
}
