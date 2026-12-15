import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type RefObject,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { ArrowDown, ArrowUp, ArrowUpDown, Check, ListFilter, Trash2 } from "lucide-react";
import { call } from "../api";
import { characterGenderLabel, defaultCharacterGenders, GenderInput } from "../forms";
import { useApplication, useText } from "../state";
import { WorkbenchEntryRow, WorkbenchSplit } from "../features/workbench/WorkbenchSplit";
import { AliasNote } from "./AliasNote";
import type { Character } from "../domain";
import {
  Button,
  Dialog,
  Empty,
  ErrorState,
  Field,
  FieldHelp,
  Input,
  Loading,
  ReadOnlyText,
  Select,
  Textarea,
} from "../ui";

export interface CharacterPanelHandle {
  flush: () => Promise<boolean>;
  add: () => Promise<void>;
}
type Flush = () => Promise<boolean>;
const entityTypes = [
  "person",
  "place",
  "organization",
  "object",
  "term",
  "unknown",
] as const;
const sortColumns = ["name", "translated_name", "variable", "updated_at"] as const;
type SortColumn = (typeof sortColumns)[number];
type SortDirection = "ascending" | "descending";
export type CharacterSort = { column: SortColumn; direction: SortDirection } | null;
export type CharacterFilters = { type: (typeof entityTypes)[number] | ""; gender: string };
export const initialCharacterFilters: CharacterFilters = { type: "", gender: "" };

export function useCharacterProfiles(game: string, active: boolean) {
  const { data } = useApplication();
  return useQuery({
    queryKey: ["characters", game, data?.settings.target_lang],
    queryFn: () => call("characters.list", { game_id: game }),
    enabled: active && Boolean(game),
  });
}

function FilterGroup({ label, value, options, onChange, disabled }: {
  label: string;
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  return (
    <DropdownMenu.RadioGroup aria-label={label} value={value} onValueChange={onChange}>
      <DropdownMenu.Label className="character-filter-label">{label}</DropdownMenu.Label>
      {options.map((option) => (
        <DropdownMenu.RadioItem
          key={option.value}
          className="popup-item menu-item"
          value={option.value}
          disabled={disabled}
          onSelect={(event) => event.preventDefault()}
        >
          <span className="control-value" title={option.label}>{option.label}</span>
          <DropdownMenu.ItemIndicator className="popup-check"><Check size={14} /></DropdownMenu.ItemIndicator>
        </DropdownMenu.RadioItem>
      ))}
    </DropdownMenu.RadioGroup>
  );
}

export function CharacterFilterControl({ game, value, onChange }: {
  game: string;
  value: CharacterFilters;
  onChange: (filters: CharacterFilters) => void;
}) {
  const t = useText();
  const { data: profiles = [] } = useCharacterProfiles(game, true);
  const genders = new Set([...defaultCharacterGenders, value.gender]);
  for (const profile of profiles) {
    if ((profile.entity_type ?? "person") === "person") genders.add(profile.gender);
  }
  const genderLabel = (gender: string) => characterGenderLabel(gender, t);
  const canFilterGender = (type: CharacterFilters["type"]) => !type || type === "person";
  const all = { value: "", label: t("characters.filter_all") };
  const label = t("workbench.filter");
  const filterTitle = [label, value.type && t(`characters.type_${value.type}`), genderLabel(value.gender)]
    .filter(Boolean).join(" · ");
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <Button size="icon" className="character-filter-trigger" aria-label={label} title={filterTitle}
          data-filtered={Boolean(value.type || value.gender)}>
          <ListFilter size={15} />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content className="popup-content menu-content character-filter-menu"
          align="end" sideOffset={4} collisionPadding={8}>
          <FilterGroup
            label={t("characters.entity_type")}
            value={value.type}
            options={[all, ...entityTypes.map((type) => ({ value: type, label: t(`characters.type_${type}`) }))]}
            onChange={(selected) => {
              const type = selected as CharacterFilters["type"];
              onChange({ type, gender: canFilterGender(type) ? value.gender : "" });
            }}
          />
          <FilterGroup
            label={t("characters.gender")}
            value={value.gender}
            options={[all, ...[...genders].filter(Boolean).map((gender) => ({ value: gender, label: genderLabel(gender) }))]}
            disabled={!canFilterGender(value.type)}
            onChange={(gender) => onChange({ ...value, gender })}
          />
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

export function CharacterSortControl({ value, onChange }: {
  value: CharacterSort;
  onChange: (value: CharacterSort) => void;
}) {
  const t = useText();
  const nextDirection = value?.direction === "ascending" ? "descending" : "ascending";
  const directionLabel = value
    ? t(`characters.sort_${nextDirection}`, { column: t(`characters.${value.column}`) })
    : t("characters.sort");
  const DirectionIcon = value ? (value.direction === "ascending" ? ArrowUp : ArrowDown) : ArrowUpDown;
  return (
    <div className="character-sort">
      <Select
        label={t("characters.sort")}
        value={value?.column ?? ""}
        options={[
          { value: "", label: t("characters.sort_default") },
          ...sortColumns.map((column) => ({ value: column, label: t(`characters.${column}`) })),
        ]}
        onChange={(column) => onChange(column
          ? { column: column as SortColumn, direction: column === "updated_at" ? "descending" : value?.direction ?? "ascending" }
          : null)}
      />
      <Button
        size="icon"
        disabled={!value}
        aria-label={directionLabel}
        title={directionLabel}
        onClick={() => value && onChange({ ...value, direction: nextDirection })}
      >
        <DirectionIcon size={15} />
      </Button>
    </div>
  );
}

function normalizedName(value: string) {
  return value.normalize("NFKC").toLowerCase();
}

function literalId(profile: Character) {
  const type = profile.entity_type ?? "person";
  return `name:${type === "person" || type === "unknown" ? "" : `${type}:`}${profile.display_name.trim()}`;
}

function EntityTypeInput({
  value = "person",
  label,
  disabled,
  onChange,
}: {
  value?: Character["entity_type"];
  label: string;
  disabled?: boolean;
  onChange: (value: NonNullable<Character["entity_type"]>) => void;
}) {
  const t = useText();
  return (
    <div title={t(`characters.type_${value}`)}>
      <Select
        label={label}
        value={value}
        disabled={disabled}
        options={entityTypes.map((type) => ({
          value: type,
          label: t(`characters.type_${type}`),
        }))}
        onChange={(type) =>
          onChange(type as NonNullable<Character["entity_type"]>)
        }
      />
    </div>
  );
}

export const CharacterPanel = forwardRef<
  CharacterPanelHandle,
  {
    game: string;
    active: boolean;
    selectedId: string | null;
    onSelect: (id: string | null) => void;
    focusedCharacter?: string | null;
    search: string;
    filters: CharacterFilters;
    sort: CharacterSort;
    splitRatio?: number;
    onSplitRatioChange: (ratio: number) => void;
  }
>(function CharacterPanel({
  game, active, selectedId, onSelect, focusedCharacter, search, filters, sort, splitRatio, onSplitRatioChange,
}, ref) {
  const queries = useQueryClient();
  const t = useText();
  const { data } = useApplication();
  const [adding, setAdding] = useState(false),
    [error, setError] = useState("");
  const writers = useRef(new Map<symbol, Flush>());
  const list = useRef<HTMLDivElement>(null);
  const translationInput = useRef<HTMLInputElement>(null);
  const placedFocus = useRef<string | null>(null);
  const newName = useRef<HTMLInputElement>(null);
  const rowKeys = useRef(new Map<string, number>()),
    nextKey = useRef(0);
  const query = useCharacterProfiles(game, active);
  const profiles = query.data ?? [];
  const previousKey = selectedId ? rowKeys.current.get(selectedId) : undefined;
  const selected = profiles.find((profile) => profile.character_id === selectedId) ??
    profiles.find((profile) => selectedId && (profile.variable_ids?.includes(selectedId) ||
      profile.promoted_from === selectedId ||
      (previousKey !== undefined && rowKeys.current.get(profile.character_id) === previousKey)));
  const resolvedId = selected?.character_id;
  useEffect(() => {
    if (active && focusedCharacter) setAdding(false);
  }, [active, focusedCharacter]);
  useEffect(() => {
    if (active && resolvedId && resolvedId !== selectedId) onSelect(resolvedId);
  }, [active, resolvedId, selectedId, onSelect]);
  const searchTerm = normalizedName(search.trim());
  useEffect(() => {
    if (list.current) list.current.scrollTop = 0;
  }, [searchTerm, filters.type, filters.gender]);
  useEffect(() => {
    if (active && resolvedId && !adding) {
      list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({
        block: "nearest",
        inline: "nearest",
      });
    }
  }, [active, resolvedId, adding]);
  useEffect(() => {
    if (!active || !focusedCharacter) {
      placedFocus.current = null;
      return;
    }
    if (placedFocus.current === focusedCharacter || resolvedId !== focusedCharacter || adding) return;
    const input = translationInput.current;
    if (!input) return;
    placedFocus.current = focusedCharacter;
    input.focus({ preventScroll: true });
    input.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [active, focusedCharacter, resolvedId, adding]);
  const flush = async () => {
    const results = await Promise.all([...writers.current.values()].map((write) => write()));
    return results.every(Boolean);
  };
  const select = async (id: string) => {
    if (id === resolvedId && !adding) return;
    if (!(await flush())) return;
    setAdding(false);
    onSelect(id);
  };
  useImperativeHandle(
    ref,
    () => ({
      add: async () => {
        if (adding) {
          newName.current?.focus();
          return;
        }
        if (!(await flush())) return;
        setError("");
        setAdding(true);
        if (list.current) list.current.scrollTop = 0;
      },
      flush,
    }),
    [adding],
  );
  const saved = async (previousId?: string, nextId?: string) => {
    if (previousId && nextId && previousId !== nextId) {
      const key = rowKeys.current.get(previousId)!;
      rowKeys.current.set(nextId, key);
    }
    const profiles = (await query.refetch()).data;
    void queries.invalidateQueries({ queryKey: ["texts", game] });
    if (previousId && nextId && previousId !== nextId) {
      onSelect(nextId);
      rowKeys.current.delete(previousId);
    }
    return profiles?.find((profile) => profile.character_id === (nextId || previousId));
  };
  const rowKey = (id: string, promotedFrom?: string) => {
    if (
      !rowKeys.current.has(id) &&
      promotedFrom &&
      rowKeys.current.has(promotedFrom)
    ) {
      rowKeys.current.set(id, rowKeys.current.get(promotedFrom)!);
      rowKeys.current.delete(promotedFrom);
    }
    if (!rowKeys.current.has(id)) rowKeys.current.set(id, nextKey.current++);
    return rowKeys.current.get(id)!;
  };
  const renaming = (previousId: string, nextId: string) => {
    const reserved = previousId !== nextId && !rowKeys.current.has(nextId);
    if (reserved) rowKeys.current.set(nextId, rowKey(previousId));
    return () => {
      if (reserved) rowKeys.current.delete(nextId);
    };
  };
  const add = async (profile: Character) => {
    setError("");
    if (
      query.data?.some((item) => item.character_id === profile.character_id)
    ) {
      setError(t("characters.exists"));
      return false;
    }
    try {
      await call("characters.add", { game_id: game, ...profile });
      await saved();
      onSelect(profile.character_id);
      setAdding(false);
      return true;
    } catch (err) {
      setError(String(err));
      return false;
    }
  };
  const visibleProfiles = profiles.filter((profile) => {
    const type = profile.entity_type ?? "person";
    if (filters.type && filters.type !== type) return false;
    if (filters.gender && (type !== "person" || (profile.gender || "unknown") !== filters.gender)) return false;
    return !searchTerm || normalizedName(profile.display_name).includes(searchTerm) ||
      normalizedName(profile.translated_name || "").includes(searchTerm) ||
      profile.variable_ids?.some((id) => normalizedName(id).includes(searchTerm));
  });
  if (sort) {
    const { column, direction } = sort;
    const order = direction === "ascending" ? 1 : -1;
    if (column === "updated_at") {
      visibleProfiles.sort((left, right) => {
        const a = left.updated_at ?? 0;
        const b = right.updated_at ?? 0;
        if (!a || !b) return a ? -1 : b ? 1 : 0;
        return (a - b) * order;
      });
    } else {
      const collator = new Intl.Collator(data?.locale.replaceAll("_", "-"),
        {numeric:true,sensitivity:"base"});
      const value = (profile: Character) => {
        switch (column) {
          case "variable": return profile.character_id.startsWith("name:") ? "" : profile.character_id;
          case "name": return profile.display_name;
          case "translated_name": return profile.translated_name || "";
        }
      };
      visibleProfiles.sort((left,right) => {
        const a=value(left).trim(), b=value(right).trim();
        if (!a || !b) return a ? -1 : b ? 1 : 0;
        return collator.compare(a,b) * order;
      });
    }
  }
  return (
    <section
      className="character-panel"
      hidden={!active}
      aria-label={t("characters.title")}
    >
      {Boolean(data?.settings.keep_original_names) && (
        <p className="character-hint muted">
          {t("characters.name_translation_hint")}
        </p>
      )}
      {query.error && (
        <ErrorState
          message={String(query.error)}
          retry={() => void query.refetch()}
        />
      )}
      {!game ? (
        <Empty title={t("desktop.game")} />
      ) : query.isLoading ? (
        <Loading />
      ) : (
        <WorkbenchSplit
          listId="workbench-character-list"
          listRef={list}
          listBusy={query.isFetching}
          ratio={splitRatio}
          onRatioChange={onSplitRatioChange}
          list={<>
            {visibleProfiles.map((profile) => {
              const id = profile.character_id;
              const variable = profile.variable_ids?.join(", ") ?? (id.startsWith("name:") ? "" : id);
              const entityType = profile.entity_type ?? "person";
              const type = t(`characters.type_${entityType}`);
              const [manualNotes, autoNotes] = [profile.manual_notes ?? profile.notes, profile.auto_notes ?? ""]
                .map((note) => note.replace(/\s+/g, " ").trim());
              const summary = [
                profile.translated_name || "—",
                entityType === "person" && characterGenderLabel(profile.gender || "unknown", t),
                manualNotes,
                autoNotes,
              ].filter(Boolean).join(" · ");
              return (
                <WorkbenchEntryRow
                  key={id}
                  data-character-id={id}
                  data-name-revealed={active && !adding && id === focusedCharacter || undefined}
                  aria-selected={!adding && id === resolvedId}
                  detail={variable ? `${type} · ${variable}` : type}
                  source={profile.display_name}
                  translation={summary}
                  title={summary}
                  onClick={() => void select(id)}
                />
              );
            })}
            {!visibleProfiles.length && (
              <Empty title={t(profiles.length ? "characters.no_results" : "characters.empty")} />
            )}
          </>}
        >
          {adding ? (
            <NewCharacterEditor
              nameInput={newName}
              writers={writers.current}
              error={error}
              onSave={add}
              onCancel={() => {
                setAdding(false);
                setError("");
              }}
            />
          ) : selected ? (
            <CharacterEditor
              key={rowKey(selected.character_id, selected.promoted_from)}
              game={game}
              profile={selected}
              translationInput={translationInput}
              writers={writers.current}
              onSaved={saved}
              onRenaming={renaming}
              onDeleted={() => onSelect(null)}
            />
          ) : (
            <Empty title={t("characters.select_entry")} />
          )}
        </WorkbenchSplit>
      )}
    </section>
  );
});

function CharacterEditor({
  game,
  profile,
  translationInput,
  writers,
  onSaved,
  onRenaming,
  onDeleted,
}: {
  game: string;
  profile: Character;
  translationInput: RefObject<HTMLInputElement | null>;
  writers: Map<symbol, Flush>;
  onSaved: (previousId?: string, nextId?: string) => Promise<Character | undefined>;
  onRenaming: (previousId: string, nextId: string) => () => void;
  onDeleted: () => void;
}) {
  const t = useText();
  const variableLocked = profile.variable_locked === true;
  const [draft, setDraft] = useState<Character | null>(null),
    [aliasDrafts, setAliasDrafts] = useState<Record<string, NonNullable<Character['aliases']>[number]>>({}),
    [error, setError] = useState(""),
    [saving, setSaving] = useState(false),
    [originalNameDraft, setOriginalNameDraft] = useState<string | null>(null),
    [originalNameChange, setOriginalNameChange] = useState<{ from: string; to: string } | null>(null),
    [confirming, setConfirming] = useState(false),
    [deleting, setDeleting] = useState(false);
  const identity = useRef(profile.character_id),
    writerId = useRef(Symbol()),
    deleted = useRef(false),
    deletion = useRef<Promise<boolean> | null>(null);
  const pending = useRef<Character | null>(null),
    desired = useRef<Character | null>(null),
    timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const originalName = useRef<string | null>(null);
  const originalNameDecision = useRef<{ result: Promise<boolean>; resolve: (value: boolean) => void } | null>(null);
  const notesEdited = useRef(false),
    autoNotesEdited = useRef(false),
    autoNotesDirty = useRef(false),
    originalNameEdited = useRef(false),
    nameEdited = useRef(false),
    typeEdited = useRef(false),
    genderEdited = useRef(false);
  const retryFields = useRef({
    notes: false,
    autoNotes: false,
    originalName: false,
    name: false,
    type: false,
    gender: false,
  });
  const chain = useRef(Promise.resolve(true));
  const savedRevision = useRef<{ base?: string; revision?: string }>(undefined);
  const flush = () => {
    clearTimeout(timer.current);
    if (deletion.current) return deletion.current;
    if (deleted.current) return Promise.resolve(true);
    if (originalNameDecision.current) return originalNameDecision.current.result;
    if (originalName.current !== null) {
      const from = (desired.current ?? profile).display_name;
      const to = originalName.current.trim();
      if (!to) {
        setError(t("characters.name_required"));
        return Promise.resolve(false);
      }
      if (from !== to) {
        let resolve!: (value: boolean) => void;
        const result = new Promise<boolean>((settle) => { resolve = settle; });
        originalNameDecision.current = { result, resolve };
        setOriginalNameChange({ from, to });
        return result;
      }
      originalName.current = null;
      setOriginalNameDraft(null);
    }
    const fields = pending.current;
    if (!fields) return chain.current;
    if (!fields.display_name.trim()) {
      setError(t("characters.name_required"));
      return Promise.resolve(false);
    }
    pending.current = null;
    const saveNotes = notesEdited.current,
      saveAutoNotes = autoNotesEdited.current,
      saveOriginalName = originalNameEdited.current,
      saveName = nameEdited.current,
      saveType = typeEdited.current,
      saveGender = genderEdited.current;
    notesEdited.current =
      autoNotesEdited.current =
      originalNameEdited.current =
      nameEdited.current =
      typeEdited.current =
      genderEdited.current =
        false;
    setSaving(true);
    chain.current = chain.current.then(async () => {
      let cancelRename: (() => void) | undefined;
      const writeNotes = saveNotes || retryFields.current.notes,
        writeAutoNotes = saveAutoNotes || retryFields.current.autoNotes,
        writeOriginalName = saveOriginalName || retryFields.current.originalName,
        writeName = saveName || retryFields.current.name,
        writeType = saveType || retryFields.current.type,
        writeGender = saveGender || retryFields.current.gender;
      retryFields.current = {
        notes: false,
        autoNotes: false,
        originalName: false,
        name: false,
        type: false,
        gender: false,
      };
      try {
        const previousId = identity.current;
        let nextId = previousId;
        if (!variableLocked) {
          nextId = !fields.character_id.trim()
            ? literalId(fields)
            : fields.character_id.startsWith("name:")
              ? writeOriginalName ? literalId(fields) : previousId
              : fields.character_id.trim();
        }
        cancelRename = onRenaming(previousId, nextId);
        const revision = savedRevision.current?.base === fields.revision
          ? savedRevision.current?.revision
          : fields.revision;
        await call("characters.update", {
          game_id: game,
          character_id: previousId,
          new_character_id: nextId,
          ...(writeOriginalName ? { display_name: fields.display_name.trim() } : {}),
          ...(writeName ? { translated_name: fields.translated_name } : {}),
          ...((writeName || writeOriginalName) && revision !== undefined ? { expected_revision: revision } : {}),
          ...(writeType ? { entity_type: fields.entity_type } : {}),
          ...(writeGender ? { gender: fields.gender } : {}),
          ...(writeNotes ? { manual_notes: fields.manual_notes ?? fields.notes } : {}),
          ...(writeAutoNotes ? { auto_notes: fields.auto_notes ?? "" } : {}),
        });
        cancelRename = undefined;
        if (identity.current === previousId) identity.current = nextId;
        const savedProfile = await onSaved(previousId, nextId);
        if (savedProfile && (!writeName || savedProfile.translated_name === fields.translated_name.trim())) {
          savedRevision.current = { base: fields.revision, revision: savedProfile.revision };
        }
        const savedLatest = desired.current === fields;
        if (savedLatest) {
          desired.current = null;
          autoNotesDirty.current = false;
        }
        setError("");
        setDraft((current) =>
          savedLatest || current === fields ? null : current,
        );
        return true;
      } catch (err) {
        if (writeNotes) retryFields.current.notes = true;
        if (writeAutoNotes) retryFields.current.autoNotes = true;
        if (writeOriginalName) retryFields.current.originalName = true;
        if (writeName) retryFields.current.name = true;
        if (writeType) retryFields.current.type = true;
        if (writeGender) retryFields.current.gender = true;
        cancelRename?.();
        if (!pending.current && desired.current === fields)
          pending.current = fields;
        setError(String(err));
        return false;
      } finally {
        setSaving(false);
      }
    });
    return chain.current;
  };
  const writer = useRef(flush);
  writer.current = flush;
  const finishOriginalNameChange = (approved: boolean) => {
    const decision = originalNameDecision.current;
    if (!decision || !originalNameChange) return;
    originalNameDecision.current = null;
    originalName.current = null;
    setOriginalNameChange(null);
    setOriginalNameDraft(null);
    setError("");
    if (approved) {
      const next = { ...(pending.current ?? desired.current ?? profile), display_name: originalNameChange.to };
      pending.current = desired.current = next;
      originalNameEdited.current = true;
      setDraft(next);
    }
    void writer.current().then(decision.resolve);
  };
  useEffect(() => {
    const previousId = identity.current;
    if (profile.character_id === previousId) return;
    identity.current = profile.character_id;
    const retarget = (value: Character | null) =>
      value?.character_id === previousId
        ? { ...value, character_id: profile.character_id }
        : value;
    const previousPending = pending.current;
    pending.current = retarget(previousPending);
    if (previousPending && desired.current === previousPending)
      desired.current = pending.current;
    setDraft(retarget);
  }, [profile.character_id]);
  useEffect(() => {
    writers.set(writerId.current, () => writer.current());
    return () => {
      writers.delete(writerId.current);
      originalNameDecision.current?.resolve(false);
      originalNameDecision.current = null;
      originalName.current = null;
      void writer.current();
    };
  }, [game, writers]);
  const remove = () => {
    clearTimeout(timer.current);
    setDeleting(true);
    deletion.current = (async () => {
      try {
        await chain.current;
        await call("characters.delete", {
          game_id: game,
          character_id: identity.current,
        });
        deleted.current = true;
        pending.current = null;
        desired.current = null;
        setConfirming(false);
        await onSaved();
        onDeleted();
        return true;
      } catch (err) {
        setError(String(err));
        return false;
      } finally {
        setDeleting(false);
        deletion.current = null;
      }
    })();
  };
  const current = draft || profile;
  const variableId = variableLocked ? profile.character_id : current.character_id;
  const savedAliases = profile.aliases ?? [];
  const aliases = Object.values({
    ...aliasDrafts,
    ...Object.fromEntries(savedAliases.map((alias) => [alias.source, alias])),
  });
  const update = (patch: Partial<Character>, immediate = false) => {
    if ("notes" in patch) notesEdited.current = true;
    if ("auto_notes" in patch) autoNotesDirty.current = autoNotesEdited.current = true;
    if ("translated_name" in patch) nameEdited.current = true;
    if ("entity_type" in patch) typeEdited.current = true;
    if ("gender" in patch) genderEdited.current = true;
    const next = { ...current, ...patch };
    if ((next.entity_type ?? "person") !== "person") next.gender = "unknown";
    setDraft(next);
    pending.current = next;
    desired.current = next;
    clearTimeout(timer.current);
    if (immediate) void flush();
    else timer.current = setTimeout(() => void writer.current(), 600);
  };
  return (
    <div className="text-editor character-editor" aria-busy={saving}>
      <div className="text-editor-heading">
        <div className="field-label-heading">
          <h3>{t("characters.name")}</h3>
          <FieldHelp label={t("characters.name")} help={t("characters.help_name")} />
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="character-delete"
          disabled={deleting}
          aria-label={`${profile.display_name} · ${t("characters.delete")}`}
          title={t("characters.delete")}
          onClick={() => setConfirming(true)}
        >
          <Trash2 size={14} />
        </Button>
      </div>
      <Input
        aria-label={`${profile.display_name} · ${t("characters.name")}`}
        value={originalNameDraft ?? current.display_name}
        disabled={deleting}
        onChange={(event) => {
          originalName.current = event.target.value;
          setOriginalNameDraft(event.target.value);
        }}
        onBlur={() => void flush()}
      />
      <Field label={t("characters.translated_name")} help={t("characters.help_translated_name")}>
        <Input
          ref={translationInput}
          aria-label={`${profile.display_name} · ${t("characters.translated_name")}`}
          value={current.translated_name}
          disabled={deleting}
          onChange={(event) => update({ translated_name: event.target.value })}
          onBlur={() => void flush()}
        />
      </Field>
      <div className="character-editor-properties">
        <Field label={t("characters.variable")} help={t("characters.help_variable")}>
          {variableLocked ? (
            <ReadOnlyText
              aria-label={`${profile.display_name} · ${t("characters.variable")}`}
              value={profile.variable_ids?.join(", ") ?? (variableId.startsWith("name:") ? "" : variableId)}
            />
          ) : (
            <Input
              aria-label={`${profile.display_name} · ${t("characters.variable")}`}
              value={profile.variable_ids?.join(", ") ?? (variableId.startsWith("name:") ? "" : variableId)}
              disabled={deleting}
              onChange={(event) => update({ character_id: event.target.value })}
              onBlur={() => void flush()}
            />
          )}
        </Field>
        <Field label={t("characters.entity_type")} help={t("characters.help_entity_type")}>
          <EntityTypeInput
            label={`${profile.display_name} · ${t("characters.entity_type")}`}
            value={current.entity_type}
            disabled={deleting}
            onChange={(entity_type) => update({ entity_type }, true)}
          />
        </Field>
        {(current.entity_type ?? "person") === "person" && (
          <Field label={t("characters.gender")} help={t("characters.help_gender")}>
            <GenderInput
              label={`${profile.display_name} · ${t("characters.gender")}`}
              value={current.gender}
              disabled={deleting}
              onChange={(gender) => update({ gender }, true)}
            />
          </Field>
        )}
      </div>
      <Field label={t("characters.manual_notes")} help={t("characters.help_manual_notes")}>
        <Textarea
          aria-label={`${profile.display_name} · ${t("characters.manual_notes")}`}
          value={current.manual_notes ?? current.notes}
          disabled={deleting}
          onChange={(event) => update({ notes: event.target.value, manual_notes: event.target.value })}
          onBlur={() => void flush()}
        />
      </Field>
      <Field label={t("characters.auto_notes")} help={t("characters.help_auto_notes")}>
        <Textarea
          aria-label={`${profile.display_name} · ${t("characters.auto_notes")}`}
          value={(autoNotesDirty.current ? current.auto_notes : profile.auto_notes) ?? ""}
          disabled={deleting}
          onChange={(event) => update({ auto_notes: event.target.value })}
          onBlur={() => void flush()}
        />
      </Field>
      {aliases.length > 0 && (
        <div className="character-aliases">
          <div className="field-label-heading">
            <h3>{t("characters.aliases")}</h3>
            <FieldHelp label={t("characters.aliases")} help={t("characters.help_aliases")} />
          </div>
          {aliases.map((alias) => (
            <AliasNote
              key={alias.source}
              game={game}
              character={profile.character_id}
              alias={alias}
              revision={profile.revision}
              present={savedAliases.some((value) => value.source === alias.source)}
              writers={writers}
              disabled={deleting}
              onSaved={() => onSaved()}
              onDirty={(dirty) => setAliasDrafts((current) => {
                const next = { ...current };
                if (dirty) next[alias.source] = alias;
                else delete next[alias.source];
                return next;
              })}
            />
          ))}
        </div>
      )}
      {error && !confirming && (
        <ErrorState message={error} retry={() => void flush()} />
      )}
      <Dialog
        open={originalNameChange !== null}
        onOpenChange={(open) => { if (!open) finishOriginalNameChange(false); }}
        title={t("characters.confirm_original_name_title")}
        description={originalNameChange ? t("characters.confirm_original_name_body", originalNameChange) : undefined}
        footer={
          <>
            <Button onClick={() => finishOriginalNameChange(false)}>{t("common.cancel")}</Button>
            <Button variant="primary" onClick={() => finishOriginalNameChange(true)}>{t("common.confirm")}</Button>
          </>
        }
      >{null}</Dialog>
      <Dialog
        open={confirming}
        onOpenChange={(open) => {
          if (!deleting) setConfirming(open);
        }}
        title={t("characters.delete")}
        description={t("characters.delete_confirm", { name: profile.display_name })}
        footer={
          <>
            <Button disabled={deleting} onClick={() => setConfirming(false)}>
              {t("common.cancel")}
            </Button>
            <Button variant="danger" disabled={deleting} onClick={remove}>
              {t("characters.delete")}
            </Button>
          </>
        }
      >
        {error && <ErrorState message={error} />}
      </Dialog>
    </div>
  );
}

function NewCharacterEditor({
  nameInput,
  error,
  onSave,
  onCancel,
  writers,
}: {
  nameInput: RefObject<HTMLInputElement | null>;
  error: string;
  onSave: (profile: Character) => Promise<boolean>;
  onCancel: () => void;
  writers: Map<symbol, Flush>;
}) {
  const t = useText();
  const [profile, setProfile] = useState<Character>({
    character_id: "",
    display_name: "",
    translated_name: "",
    gender: "unknown",
    entity_type: "person",
    notes: "",
  });
  const [saving, setSaving] = useState(false);
  const [nameRequired, setNameRequired] = useState(false);
  const inFlight = useRef<Promise<boolean> | null>(null);
  const writerId = useRef(Symbol());
  const save = () => {
    if (!profile.display_name.trim()) {
      const hasDraft = Boolean(profile.character_id.trim() || profile.translated_name.trim() ||
        profile.notes.trim() || profile.entity_type !== "person" || profile.gender !== "unknown");
      setNameRequired(hasDraft);
      if (hasDraft) nameInput.current?.focus();
      return Promise.resolve(!hasDraft);
    }
    if (inFlight.current) return inFlight.current;
    setSaving(true);
    inFlight.current = onSave({
      ...profile,
      display_name: profile.display_name.trim(),
      character_id: profile.character_id.trim() || literalId(profile),
    }).finally(() => {
      setSaving(false);
      inFlight.current = null;
    });
    return inFlight.current;
  };
  const writer = useRef(save);
  writer.current = save;
  useEffect(() => {
    writers.set(writerId.current, () => writer.current());
    return () => {
      writers.delete(writerId.current);
    };
  }, [writers]);
  const update = (fields: Partial<Character>) =>
    setProfile((old) => {
      const next = { ...old, ...fields };
      if (next.entity_type !== "person") next.gender = "unknown";
      return next;
    });
  return (
    <div
      className="text-editor character-editor character-new"
      aria-busy={saving}
      onKeyDown={(event) => {
        if (saving || event.defaultPrevented || event.nativeEvent.isComposing) return;
        if (event.key === "Escape") {
          event.preventDefault();
          onCancel();
        } else if (event.key === "Enter" && event.target instanceof HTMLInputElement) {
          event.preventDefault();
          void save();
        }
      }}
    >
      <div className="character-new-fields">
      <Field label={t("characters.name")} help={t("characters.help_name")} error={nameRequired ? t("characters.name_required") : undefined}>
        <Input
          ref={nameInput}
          autoFocus
          disabled={saving}
          aria-label={t("characters.name")}
          value={profile.display_name}
          onChange={(event) => {
            setNameRequired(false);
            update({ display_name: event.target.value });
          }}
        />
      </Field>
      <Field label={t("characters.translated_name")} help={t("characters.help_translated_name")}>
        <Input
          disabled={saving}
          aria-label={t("characters.translated_name")}
          value={profile.translated_name}
          onChange={(event) => update({ translated_name: event.target.value })}
        />
      </Field>
      <div className="character-editor-properties">
        <Field label={t("characters.variable_optional")} help={t("characters.help_variable")}>
          <Input
            disabled={saving}
            aria-label={t("characters.variable_optional")}
            value={profile.character_id}
            onChange={(event) => update({ character_id: event.target.value })}
          />
        </Field>
        <Field label={t("characters.entity_type")} help={t("characters.help_entity_type")}>
          <EntityTypeInput
            disabled={saving}
            label={t("characters.entity_type")}
            value={profile.entity_type}
            onChange={(entity_type) => update({ entity_type })}
          />
        </Field>
        {profile.entity_type === "person" && (
          <Field label={t("characters.gender")} help={t("characters.help_gender")}>
            <GenderInput
              disabled={saving}
              label={t("characters.gender")}
              value={profile.gender}
              onChange={(gender) => update({ gender })}
            />
          </Field>
        )}
      </div>
      <Field label={t("characters.manual_notes")} help={t("characters.help_manual_notes")}>
        <Textarea
          disabled={saving}
          aria-label={t("characters.manual_notes")}
          value={profile.notes}
          onChange={(event) => update({ notes: event.target.value })}
        />
      </Field>
      {error && <ErrorState message={error} />}
      </div>
      <div className="actions character-editor-actions">
        <Button disabled={saving} onClick={onCancel}>{t("common.cancel")}</Button>
        <Button
          variant="primary"
          disabled={saving || !profile.display_name.trim()}
          onClick={() => void save()}
        >
          {t("common.save")}
        </Button>
      </div>
    </div>
  );
}
