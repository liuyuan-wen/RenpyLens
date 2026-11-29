// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { createRef, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CharacterPanel, CharacterSortControl, initialCharacterFilters, type CharacterPanelHandle, type CharacterSort } from "./CharacterPanel";
import { call } from "../api";
import { SettingsProvider } from "../state";
import { UiProvider } from "../ui";
import type { Character } from "../domain";

vi.mock("../api", () => ({ call: vi.fn() }));
beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

test("automatic notes stay separate and survive a manual note save", async () => {
  const save=vi.fn(async(_params: unknown)=>{});
  const {ref,profile,client}=setup(save,async()=>{}, {auto_notes:"Learned fact",manual_notes:"User fact"});
  const automatic=await screen.findByRole('textbox',{name:'Eileen · characters.auto_notes'});
  const manual=screen.getByRole('textbox',{name:'Eileen · characters.manual_notes'});
  expect(automatic).toHaveProperty('readOnly',false);
  expect(automatic).toHaveProperty('value','Learned fact');
  fireEvent.change(manual,{target:{value:'Edited user fact'}});
  profile.auto_notes='New learned fact';
  await act(async()=>{await client.refetchQueries({queryKey:['characters','game-a']})});
  await waitFor(()=>expect(automatic).toHaveProperty('value','New learned fact'));
  expect(manual).toHaveProperty('value','Edited user fact');
  await act(async()=>{await ref.current!.flush()});
  expect(save.mock.calls[0][0]).toMatchObject({manual_notes:'Edited user fact'});
  expect(save.mock.calls[0][0]).not.toHaveProperty('notes');
  expect(save.mock.calls[0][0]).not.toHaveProperty('auto_notes');
  expect(profile.auto_notes).toBe('New learned fact');
});

test("editing automatic notes does not turn them into manual notes", async () => {
  const save=vi.fn(async(_params: unknown)=>{});
  const {ref,profile}=setup(save,async()=>{}, {auto_notes:"Old learned fact",manual_notes:"Protected user fact"});
  const automatic=await screen.findByRole('textbox',{name:'Eileen · characters.auto_notes'});
  fireEvent.change(automatic,{target:{value:'Corrected learned fact'}});
  await act(async()=>{await ref.current!.flush()});
  expect(save.mock.calls[0][0]).toMatchObject({auto_notes:'Corrected learned fact'});
  expect(save.mock.calls[0][0]).not.toHaveProperty('manual_notes');
  expect(save.mock.calls[0][0]).not.toHaveProperty('notes');
  expect(profile.auto_notes).toBe('Corrected learned fact');
  expect(profile.manual_notes).toBe('Protected user fact');
});

function setup(
  save: (params: any) => Promise<void>,
  remove: (params: any) => Promise<void> = async () => {},
  initial: Partial<
    Pick<Character, "character_id" | "promoted_from" | "entity_type" | "manual_notes" | "auto_notes">
  > = {},
) {
  const profile = {
    character_id: "e",
    display_name: "Eileen",
    translated_name: "艾琳",
    gender: "female",
    notes: "",
    manual_notes: "",
    auto_notes: "",
    entity_type: "person" as Character["entity_type"],
    ...initial,
  };
  let present = true;
  const otherProfiles: Character[] = [];
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "state.get") return { settings: { target_lang: "Chinese" }, messages: {
      'characters.sort_ascending':'{column} ascending',
      'characters.sort_descending':'{column} descending',
    } } as never;
    if (method === "characters.list")
      return [...(present ? [{ ...profile }] : []), ...otherProfiles.map((item) => ({ ...item }))] as never;
    if (method === "characters.update") {
      await save(params);
      Object.assign(profile, params);
      if (params && "new_character_id" in params)
        profile.character_id = params.new_character_id as string;
    }
    if (method === "characters.delete") {
      await remove(params);
      present = false;
    }
    return undefined as never;
  });
  const ref = createRef<CharacterPanelHandle>();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function TestPanel() {
    const [selected, select] = useState<string | null>(profile.character_id);
    const [sort, setSort] = useState<CharacterSort>(null);
    return <>
      <CharacterSortControl value={sort} onChange={setSort} />
      <CharacterPanel ref={ref} game="game-a" active selectedId={selected} onSelect={select}
        search="" filters={initialCharacterFilters} sort={sort} onSplitRatioChange={() => {}} />
    </>;
  }
  render(
    <QueryClientProvider client={client}>
      <UiProvider>
        <SettingsProvider>
          <TestPanel />
        </SettingsProvider>
      </UiProvider>
    </QueryClientProvider>,
  );
  return { ref, profile, client, otherProfiles };
}

test.each(['zh_CN','en_US'])("automatic UI language resolved to %s sorts names and variables without losing drafts", async (locale) => {
  const {client,profile,ref,otherProfiles}=setup(async()=>{});
  await screen.findByRole('textbox',{name:'Eileen · characters.name'});
  await act(async()=>{
    const application=client.getQueryData<{settings:Record<string,unknown>}>(['application'])!;
    client.setQueryData(['application'],{...application,locale,settings:{...application.settings,ui_language:'auto'}});
  });
  const records=[{...profile,translated_name:'Beta'},
    {...profile,character_id:'z2',display_name:'Zelda',translated_name:'Alpha',entity_type:'place' as const},
    {...profile,character_id:'z10',display_name:'Anna',translated_name:'Gamma',gender:'male'}];
  profile.translated_name = 'Beta';
  otherProfiles.push(records[1], records[2]);
  await act(async()=>{client.setQueryData(['characters','game-a','Chinese'],records)});
  const note=screen.getByRole('textbox',{name:'Eileen · characters.manual_notes'});
  fireEvent.change(note,{target:{value:'Pending note'}});
  const names = () => [...document.querySelectorAll('[data-character-id] p:first-of-type')].map((name) => name.textContent);
  const sort = async (label: string) => {
    fireEvent.keyDown(screen.getByRole('combobox', { name: 'characters.sort' }), { key: 'Enter' });
    fireEvent.click(await screen.findByRole('option', { name: label }));
  };
  const cases:[string,string[],string[]][]=[
    ['variable',['Eileen','Zelda','Anna'],['Anna','Zelda','Eileen']],
    ['name',['Anna','Eileen','Zelda'],['Zelda','Eileen','Anna']],
    ['translated_name',['Zelda','Eileen','Anna'],['Anna','Eileen','Zelda']],
  ];
  for(const [column,ascending,descending] of cases){
    await sort(`characters.${column}`);
    expect(names()).toEqual(ascending);
    fireEvent.click(screen.getByRole('button', { name: `characters.${column} descending` }));
    expect(names()).toEqual(descending);
    fireEvent.click(screen.getByRole('button', { name: `characters.${column} ascending` }));
  }
  await sort('characters.sort_default');
  expect(names()).toEqual(['Eileen','Zelda','Anna']);
  expect(screen.getByRole('textbox',{name:'Eileen · characters.manual_notes'})).toBe(note);
  expect(note).toHaveProperty('value','Pending note');
  expect(records.map(row=>row.display_name)).toEqual(['Eileen','Zelda','Anna']);
  await act(async()=>{expect(await ref.current!.flush()).toBe(true)});
});

test("the manual note is edited independently and background refresh preserves its draft", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const { ref, profile, client } = setup(save);
  const notes = await screen.findByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  profile.manual_notes = "Human note.\nLearned nickname.";
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["characters", "game-a"] });
  });
  await waitFor(() =>
    expect(notes).toHaveProperty("value", "Human note.\nLearned nickname."),
  );
  expect(document.querySelectorAll("textarea")).toHaveLength(2);
  fireEvent.change(notes, { target: { value: "My corrected complete note." } });
  profile.manual_notes = "Human note.\nA newer machine note.";
  profile.gender = "male";
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["characters", "game-a"] });
  });
  expect(notes).toHaveProperty("value", "My corrected complete note.");
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[0][0].manual_notes).toBe("My corrected complete note.");
  expect(save.mock.calls[0][0]).not.toHaveProperty("gender");
  expect(profile.gender).toBe("male");
});

test("saving a translated name does not submit or take over the notes", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const { ref } = setup(save);
  const name = await screen.findByRole("textbox", {
    name: "Eileen · characters.translated_name",
  });
  fireEvent.change(name, { target: { value: "艾琳娜" } });
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[0][0].translated_name).toBe("艾琳娜");
  expect(save.mock.calls[0][0]).not.toHaveProperty("manual_notes");
  expect(save.mock.calls[0][0]).not.toHaveProperty("entity_type");
  expect(save.mock.calls[0][0]).not.toHaveProperty("gender");
});

test("an explicit gender edit submits only gender and a failed save keeps it for retry", async () => {
  const save = vi
    .fn()
    .mockRejectedValueOnce(new Error("temporary write failure"))
    .mockResolvedValue(undefined);
  const { ref, profile } = setup(save);
  const gender = await screen.findByRole("button", {
    name: "Eileen · characters.gender",
  });
  fireEvent.keyDown(gender, { key: "Enter" });
  fireEvent.click(
    await screen.findByRole("menuitemradio", { name: "characters.other" }),
  );
  await act(async () => {
    expect(await ref.current!.flush()).toBe(false);
  });
  expect(save.mock.calls[0][0].gender).toBe("other");
  expect(save.mock.calls[0][0]).not.toHaveProperty("manual_notes");
  expect(save.mock.calls[0][0]).not.toHaveProperty("translated_name");
  expect(save.mock.calls[0][0]).not.toHaveProperty("entity_type");
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[1][0].gender).toBe("other");
  expect(profile.gender).toBe("other");
  fireEvent.change(
    screen.getByRole("textbox", { name: "Eileen · characters.manual_notes" }),
    {
      target: { value: "A name note." },
    },
  );
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[2][0]).not.toHaveProperty("gender");
});

test("a queued name edit retries a failed gender edit", async () => {
  let rejectFirst: (error: Error) => void = () => {};
  const first = new Promise<void>((_, reject) => {
    rejectFirst = reject;
  });
  const save = vi.fn().mockReturnValueOnce(first).mockResolvedValue(undefined);
  const { ref, profile } = setup(save);
  const gender = await screen.findByRole("button", {
    name: "Eileen · characters.gender",
  });
  fireEvent.keyDown(gender, { key: "Enter" });
  fireEvent.click(
    await screen.findByRole("menuitemradio", { name: "characters.unknown" }),
  );
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  fireEvent.change(
    screen.getByRole("textbox", {
      name: "Eileen · characters.translated_name",
    }),
    {
      target: { value: "新译名" },
    },
  );
  await act(async () => {
    const pending = ref.current!.flush();
    rejectFirst(new Error("temporary write failure"));
    expect(await pending).toBe(true);
  });
  expect(save.mock.calls[1][0].gender).toBe("unknown");
  expect(profile.gender).toBe("unknown");
  expect(profile.translated_name).toBe("新译名");
});

test("editing notes on a reclassified legacy entry preserves its identity and automatic type", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const { ref } = setup(save, undefined, {
    character_id: "name:Eileen",
    entity_type: "organization",
  });
  const notes = await screen.findByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  fireEvent.change(notes, {
    target: { value: "An organization using this name." },
  });
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[0][0].new_character_id).toBe("name:Eileen");
  expect(save.mock.calls[0][0]).not.toHaveProperty("entity_type");
});

test("an explicit type change protects only the type and keeps a legacy identity", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const { ref } = setup(save, undefined, {
    character_id: "name:Eileen",
    entity_type: "unknown",
  });
  const input = await screen.findByRole("combobox", {
    name: "Eileen · characters.entity_type",
  });
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.click(
    await screen.findByRole("option", { name: "characters.type_organization" }),
  );
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[0][0].entity_type).toBe("organization");
  expect(save.mock.calls[0][0].new_character_id).toBe("name:Eileen");
  expect(save.mock.calls[0][0]).not.toHaveProperty("manual_notes");
  expect(save.mock.calls[0][0]).not.toHaveProperty("translated_name");
});

test.each(["place", "organization", "object", "term", "unknown"] as const)(
  "%s entries do not offer a gender editor",
  async (entity_type) => {
    setup(vi.fn(), undefined, { entity_type });
    await screen.findByRole("combobox", {
      name: "Eileen · characters.entity_type",
    });
    expect(
      screen.queryByRole("button", { name: "Eileen · characters.gender" }),
    ).toBeNull();
  },
);

test("changing a person into a place immediately removes its gender editor", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const { ref } = setup(save);
  const input = await screen.findByRole("combobox", {
    name: "Eileen · characters.entity_type",
  });
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.click(
    await screen.findByRole("option", { name: "characters.type_place" }),
  );
  expect(
    screen.queryByRole("button", { name: "Eileen · characters.gender" }),
  ).toBeNull();
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[0][0].entity_type).toBe("place");
});

test("discovering the engine variable keeps the literal character's row and note draft", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  const { ref, profile, client } = setup(save, undefined, {
    character_id: "name:Eileen",
  });
  const notes = await screen.findByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  fireEvent.change(notes, { target: { value: "My pending complete note." } });
  Object.assign(profile, { character_id: "e", promoted_from: "name:Eileen" });
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["characters", "game-a"] });
  });
  await waitFor(() =>
    expect(
      screen.getByRole("textbox", { name: "Eileen · characters.variable" }),
    ).toHaveProperty("value", "e"),
  );
  expect(
    screen.getByRole("textbox", { name: "Eileen · characters.manual_notes" }),
  ).toBe(notes);
  expect(notes).toHaveProperty("value", "My pending complete note.");
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[0][0].character_id).toBe("e");
  expect(save.mock.calls[0][0].manual_notes).toBe("My pending complete note.");
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  try {
    await act(async () => {
      client.setQueryData(
        ["characters", "game-a", "Chinese"],
        [
          { ...profile },
          {
            ...profile,
            character_id: "name:Eileen",
            promoted_from: undefined,
            manual_notes: "A different person with the same name.",
          },
        ],
      );
    });
    const sameName = document.querySelector<HTMLButtonElement>('[data-character-id="name:Eileen"]')!;
    expect(sameName.getAttribute("aria-selected")).toBe("false");
    fireEvent.click(sameName);
    await waitFor(() => expect(sameName.getAttribute("aria-selected")).toBe("true"));
    expect(screen.getByRole("textbox", { name: "Eileen · characters.manual_notes" }))
      .toHaveProperty("value", "A different person with the same name.");
    expect(errors).not.toHaveBeenCalled();
  } finally {
    errors.mockRestore();
  }
});

test("failed earlier character write cannot requeue over a newer queued draft", async () => {
  let rejectFirst: (error: Error) => void = () => {};
  const first = new Promise<void>((_, reject) => {
    rejectFirst = reject;
  });
  const save = vi.fn().mockReturnValueOnce(first).mockResolvedValue(undefined);
  const { ref, profile } = setup(save);
  const input = await screen.findByRole("textbox", {
    name: "Eileen · characters.translated_name",
  });
  fireEvent.change(input, { target: { value: "old draft" } });
  fireEvent.blur(input);
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  fireEvent.change(input, { target: { value: "new draft" } });
  fireEvent.blur(input);
  await act(async () => {
    rejectFirst(new Error("disk temporarily unavailable"));
  });
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save).toHaveBeenCalledTimes(2);
  expect(profile.translated_name).toBe("new draft");
  expect(input).toHaveProperty("value", "new draft");
  expect(save.mock.calls.every(([params]) => params.game_id === "game-a")).toBe(
    true,
  );
});

test("a queued name edit retries failed notes without taking over notes on later edits", async () => {
  let rejectFirst: (error: Error) => void = () => {};
  const first = new Promise<void>((_, reject) => {
    rejectFirst = reject;
  });
  const save = vi.fn().mockReturnValueOnce(first).mockResolvedValue(undefined);
  const { ref, profile } = setup(save);
  const notes = await screen.findByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  fireEvent.change(notes, { target: { value: "My full protected note." } });
  fireEvent.blur(notes);
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  const original = screen.getByRole("textbox", { name: "Eileen · characters.name" });
  fireEvent.change(original, { target: { value: "Eileen Smith" } });
  fireEvent.blur(original);
  await act(async () => {
    rejectFirst(new Error("temporary write failure"));
  });
  const confirmation = await screen.findByRole("dialog", { name: "characters.confirm_original_name_title" });
  fireEvent.click(within(confirmation).getByRole("button", { name: "common.confirm" }));
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[1][0].manual_notes).toBe("My full protected note.");
  expect(profile.manual_notes).toBe("My full protected note.");
  expect(await screen.findByRole("textbox", {
    name: "Eileen Smith · characters.manual_notes",
  })).toHaveProperty("value", "My full protected note.");
  fireEvent.change(
    screen.getByRole("textbox", {
      name: "Eileen Smith · characters.translated_name",
    }),
    {
      target: { value: "艾琳·史密斯" },
    },
  );
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls[2][0]).not.toHaveProperty("manual_notes");
});

test("character persistence failure keeps the draft and blocks leaving until retry succeeds", async () => {
  const save = vi
    .fn()
    .mockRejectedValueOnce(new Error("disk full"))
    .mockResolvedValue(undefined);
  const { ref } = setup(save);
  const input = await screen.findByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  fireEvent.change(input, { target: { value: "unsaved notes" } });
  await act(async () => {
    expect(await ref.current!.flush()).toBe(false);
  });
  expect(screen.getByRole("alert").textContent).toContain("disk full");
  expect(input).toHaveProperty("value", "unsaved notes");
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(screen.queryByRole("alert")).toBeNull();
});

test("renaming a variable keeps the row and sends queued edits to its new identity", async () => {
  let finish: () => void = () => {};
  const first = new Promise<void>((resolve) => {
    finish = resolve;
  });
  const save = vi.fn().mockReturnValueOnce(first).mockResolvedValue(undefined);
  const { ref, profile, client } = setup(save);
  const variable = await screen.findByRole("textbox", {
    name: "Eileen · characters.variable",
  });
  fireEvent.change(variable, { target: { value: "heroine" } });
  fireEvent.blur(variable);
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  // The core can publish a committed change before its RPC response arrives.
  profile.character_id = "heroine";
  await act(async () => {
    await client.invalidateQueries({ queryKey: ["characters", "game-a"] });
  });
  expect(
    screen.getByRole("textbox", { name: "Eileen · characters.variable" }),
  ).toBe(variable);
  const notes = screen.getByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  fireEvent.change(notes, { target: { value: "newer notes" } });
  fireEvent.blur(notes);
  await act(async () => {
    finish();
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(save.mock.calls.map(([params]) => params.character_id)).toEqual([
    "e",
    "heroine",
  ]);
  expect(profile.manual_notes).toBe("newer notes");
  expect(
    screen.getByRole("textbox", { name: "Eileen · characters.variable" }),
  ).toBe(variable);
  const name = screen.getByRole("textbox", {
    name: "Eileen · characters.name",
  });
  fireEvent.change(name, { target: { value: "Elle" } });
  fireEvent.blur(name);
  const confirmation = await screen.findByRole("dialog", { name: "characters.confirm_original_name_title" });
  fireEvent.click(within(confirmation).getByRole("button", { name: "common.confirm" }));
  await act(async () => {
    expect(await ref.current!.flush()).toBe(true);
  });
  expect(profile.display_name).toBe("Elle");
});

test("only confirmed original-name edits are sent, and cancel keeps a pending translation edit", async () => {
  const save = vi.fn(async (_params: unknown) => {});
  const { profile, ref } = setup(save);
  const original = await screen.findByRole("textbox", { name: "Eileen · characters.name" });
  const translation = screen.getByRole("textbox", { name: "Eileen · characters.translated_name" });
  fireEvent.change(translation, { target: { value: "艾琳娜" } });
  fireEvent.change(original, { target: { value: "Elle" } });
  fireEvent.blur(original);
  const dialog = await screen.findByRole("dialog", { name: "characters.confirm_original_name_title" });
  expect(save).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "common.cancel" }));
  await act(async () => { expect(await ref.current!.flush()).toBe(true); });
  expect(original).toHaveProperty("value", "Eileen");
  expect(save.mock.calls[0][0]).toMatchObject({ translated_name: "艾琳娜" });
  expect(save.mock.calls[0][0]).not.toHaveProperty("display_name");

  fireEvent.change(original, { target: { value: "Elle" } });
  fireEvent.blur(original);
  const confirm = await screen.findByRole("dialog", { name: "characters.confirm_original_name_title" });
  expect(save).toHaveBeenCalledTimes(1);
  fireEvent.click(within(confirm).getByRole("button", { name: "common.confirm" }));
  await act(async () => { expect(await ref.current!.flush()).toBe(true); });
  expect(save.mock.calls[1][0]).toMatchObject({ display_name: "Elle" });
  expect(save.mock.calls[1][0]).not.toHaveProperty("translated_name");
  expect(profile).toMatchObject({ display_name: "Elle", translated_name: "艾琳娜" });
});

test("deletion waits for a pending save, preserves the row on failure and retries without recreating it", async () => {
  let finish: () => void = () => {};
  const save = vi.fn(
    () =>
      new Promise<void>((resolve) => {
        finish = resolve;
      }),
  );
  const remove = vi
    .fn()
    .mockRejectedValueOnce(new Error("delete failed"))
    .mockResolvedValue(undefined);
  setup(save, remove);
  const notes = await screen.findByRole("textbox", {
    name: "Eileen · characters.manual_notes",
  });
  fireEvent.change(notes, { target: { value: "pending notes" } });
  fireEvent.blur(notes);
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  fireEvent.click(
    screen.getByRole("button", { name: "Eileen · characters.delete" }),
  );
  let dialog = screen.getByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: "characters.delete" }),
  );
  expect(remove).not.toHaveBeenCalled();
  await act(async () => {
    finish();
  });
  await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
  expect(notes).toHaveProperty("isConnected", true);
  expect(within(dialog).getByRole("alert").textContent).toContain(
    "delete failed",
  );
  fireEvent.click(
    within(dialog).getByRole("button", { name: "characters.delete" }),
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(
    screen.queryByRole("textbox", { name: "Eileen · characters.manual_notes" }),
  ).toBeNull();
  expect(save).toHaveBeenCalledTimes(1);
  expect(remove).toHaveBeenLastCalledWith({
    game_id: "game-a",
    character_id: "e",
  });
});
