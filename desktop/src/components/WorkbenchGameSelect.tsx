import { useId, useRef, useState, type ComponentProps } from "react";
import * as Menu from "@radix-ui/react-dropdown-menu";
import { Check, ChevronDown, Search } from "lucide-react";
import { Input, type ManagedSelect } from "@renpylens/ui";
import { useApplication, useText } from "../state";

type Props = ComponentProps<typeof ManagedSelect>;
type Option = Props["options"][number];
const labelOf = (item: Option) => item.label ?? item.value;
const fold = (text: string) => text.normalize("NFKC").toLowerCase();

export function WorkbenchGameSelect({
  className,
  value,
  label,
  options,
  disabled,
  messages,
  onSelect,
  onRemove,
  removeIcon,
}: Props) {
  const t = useText();
  const current = useApplication().data?.game;
  const input = useRef<HTMLInputElement>(null);
  const activeRow = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const pendingRemove = useRef<string | null>(null);
  const id = useId();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [highlight, setHighlight] = useState<string>();
  const selected = options.find((item) => item.value === value)?.label ?? value;
  const currentLabel = options.find(
    (item) => item.value === current?.cache_id,
  )?.label;
  const query = fold(search.trim());
  const visible = options.filter(
    (item) =>
      !query ||
      fold(labelOf(item)).includes(query) ||
      (!item.removable &&
        current &&
        fold(currentLabel || current.title || "").includes(query)),
  );
  const enabled = visible.filter((item) => !item.disabled);
  const active = enabled.find((item) => item.value === highlight) ?? enabled[0];
  const activeId = id + "-active";

  function changeOpen(next: boolean) {
    setOpen(next);
    setSearch("");
    setHighlight(undefined);
  }

  return (
    <div className={`managed-select ${className}`}>
      <Menu.Root modal={false} open={open} onOpenChange={changeOpen}>
        <Menu.Trigger
          className="button dropdown-trigger select-trigger"
          aria-label={label}
          disabled={disabled}
        >
          <span className="control-value" title={selected}>
            {selected || messages.choose}
          </span>
          <ChevronDown
            className="dropdown-arrow"
            size={14}
            strokeWidth={1.75}
            aria-hidden
          />
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Content
            className="popup-content menu-content managed-select-content workbench-game-menu"
            align="start"
            sideOffset={4}
            collisionPadding={8}
            onEscapeKeyDown={(event) => {
              if (event.isComposing) event.preventDefault();
            }}
            onFocus={(event) => {
              if (event.target === event.currentTarget) input.current?.focus();
            }}
            onCloseAutoFocus={(event) => {
              if (pendingRemove.current !== null) {
                event.preventDefault();
                const game = pendingRemove.current;
                pendingRemove.current = null;
                void onRemove(game);
              }
            }}
          >
            <div className="search">
              <Search size={13} />
              <Input
                ref={input}
                autoFocus
                aria-label={t("workbench.search_game")}
                placeholder={t("workbench.search_game")}
                value={search}
                aria-activedescendant={active ? activeId : undefined}
                aria-controls={id}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setHighlight(undefined);
                  if (list.current) list.current.scrollTop = 0;
                }}
                onKeyDown={(event) => {
                  event.stopPropagation();
                  if (event.nativeEvent.isComposing || !active) return;
                  if (event.key === "Enter") {
                    event.preventDefault();
                    activeRow.current?.click();
                  } else if (
                    event.key === "ArrowDown" ||
                    event.key === "ArrowUp"
                  ) {
                    event.preventDefault();
                    const step = event.key === "ArrowDown" ? 1 : -1;
                    const next =
                      enabled[
                        (enabled.indexOf(active) + step + enabled.length) %
                          enabled.length
                      ];
                    setHighlight(next.value);
                    requestAnimationFrame(() =>
                      activeRow.current?.scrollIntoView?.({ block: "nearest" }),
                    );
                  }
                }}
              />
            </div>
            <div className="managed-select-options" id={id} ref={list}>
              {!visible.length && (
                <div role="status" className="muted">
                  {t("workbench.no_matching_games")}
                </div>
              )}
              <Menu.RadioGroup value={value}>
                {visible.map((item) => (
                  <div key={item.value} className="managed-select-row">
                    <Menu.RadioItem
                      id={item === active ? activeId : undefined}
                      ref={item === active ? activeRow : undefined}
                      className="popup-item menu-item"
                      value={item.value}
                      disabled={item.disabled}
                      textValue={labelOf(item)}
                      data-active={item === active || undefined}
                      onPointerMove={(event) => {
                        event.preventDefault();
                        if (!item.disabled) setHighlight(item.value);
                      }}
                      onPointerLeave={(event) => event.preventDefault()}
                      onSelect={() => void onSelect(item.value)}
                    >
                      <span className="control-value" title={labelOf(item)}>
                        {labelOf(item)}
                      </span>
                      <Menu.ItemIndicator className="popup-check">
                        <Check size={14} />
                      </Menu.ItemIndicator>
                    </Menu.RadioItem>
                    {item.removable && (
                      <div className="managed-select-action">
                        <Menu.Item
                          asChild
                          onPointerMove={(event) => event.preventDefault()}
                          onPointerLeave={(event) => event.preventDefault()}
                          onSelect={() => {
                            pendingRemove.current = item.value;
                          }}
                        >
                          <button
                            type="button"
                            className="popup-item managed-select-remove"
                            aria-label={messages.remove + " " + labelOf(item)}
                          >
                            {removeIcon}
                          </button>
                        </Menu.Item>
                      </div>
                    )}
                  </div>
                ))}
              </Menu.RadioGroup>
            </div>
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
    </div>
  );
}
