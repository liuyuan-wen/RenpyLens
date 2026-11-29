import * as React from "react";
import { Eye, EyeOff, ChevronDown } from "lucide-react";
import { Button, IconButton, Input, Menu, SectionTitle } from "./index";
import { useUiText } from "./provider";

export function Password({
  value,
  onChange,
  label,
  disabled,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
  disabled?: boolean;
  placeholder?: string;
}) {
  const [visible, setVisible] = React.useState(false),
    t = useUiText();
  return (
    <div className="password input-action">
      <Input
        aria-label={label}
        type={visible ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        placeholder={placeholder}
        autoComplete="off"
      />
      <IconButton
        label={t("common.show_hide_key")}
        disabled={disabled}
        onClick={() => setVisible(!visible)}
      >
        {visible ? <EyeOff size={14} /> : <Eye size={14} />}
      </IconButton>
    </div>
  );
}
export function MultiSelect({
  value,
  options,
  onChange,
  label,
  disabled,
}: {
  value: string[];
  options: Array<{ value: string; label: string; disabled?: boolean }>;
  onChange: (values: string[]) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <Menu
      label={label}
      disabled={disabled}
      items={options.map((option) => ({
        id: option.value,
        label: option.label,
        disabled: option.disabled,
        checked: value.includes(option.value),
        onSelect: () =>
          onChange(
            value.includes(option.value)
              ? value.filter((v) => v !== option.value)
              : [...value, option.value],
          ),
      }))}
    />
  );
}
export function Slider({
  value,
  onChange,
  min = 0,
  max = 100,
  step = 1,
  label,
  disabled,
  unit,
}: {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  step?: number;
  label: string;
  disabled?: boolean;
  unit?: string;
}) {
  return (
    <div className="rl-slider">
      <input
        aria-label={label}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <Input
        aria-label={label}
        type="number"
        min={min}
        max={max}
        step={step}
        unit={unit}
        value={value}
        disabled={disabled}
        onChange={(e) => {
          if (e.target.value !== "") onChange(Number(e.target.value));
        }}
      />
    </div>
  );
}
export function RadioGroup({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string;
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const name = React.useId();
  return (
    <div role="radiogroup" aria-label={label} className="rl-stack">
      {options.map((option) => (
        <label key={option.value}>
          <input
            className="rl-radio"
            type="radio"
            name={name}
            value={option.value}
            checked={value === option.value}
            disabled={disabled}
            onChange={() => onChange(option.value)}
          />{" "}
          {option.label}
        </label>
      ))}
    </div>
  );
}
export function Collapsible({
  title,
  children,
  defaultOpen = false,
}: {
  title: string;
  children: React.ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = React.useState(defaultOpen);
  return (
    <details
      className="settings-group"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="group-header">
        <SectionTitle>{title}</SectionTitle>
        <ChevronDown
          size={16}
          aria-hidden="true"
          className="rl-collapse-arrow"
        />
      </summary>
      <div className="group-content">{children}</div>
    </details>
  );
}
export function Tabs({
  tabs,
  label,
  value,
  onValueChange,
  variant = "buttons",
}: {
  tabs: Array<{ id: string; label: string; content: React.ReactNode }>;
  label: string;
  value?: string;
  onValueChange?: (value: string) => void;
  variant?: "buttons" | "underline";
}) {
  const [internal, setInternal] = React.useState(tabs[0]?.id),
    prefix = React.useId();
  const selected = value ?? internal;
  const setSelected = (id: string) => {
    setInternal(id);
    onValueChange?.(id);
  };
  const active = tabs.some((tab) => tab.id === selected)
    ? selected
    : tabs[0]?.id;
  return (
    <div>
      <div
        role="tablist"
        aria-label={label}
        className={variant === "underline" ? "rl-tabs-underline" : "actions"}
      >
        {tabs.map((tab, i) => (
          <Button
            key={tab.id}
            role="tab"
            id={`${prefix}-${tab.id}`}
            aria-selected={active === tab.id}
            aria-controls={`${prefix}-panel-${tab.id}`}
            tabIndex={active === tab.id ? 0 : -1}
            variant={
              variant === "underline"
                ? "ghost"
                : active === tab.id
                  ? "primary"
                  : "default"
            }
            onClick={() => setSelected(tab.id)}
            onKeyDown={(event) => {
              const index =
                event.key === "ArrowRight"
                  ? (i + 1) % tabs.length
                  : event.key === "ArrowLeft"
                    ? (i + tabs.length - 1) % tabs.length
                    : event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? tabs.length - 1
                        : -1;
              if (index >= 0) {
                event.preventDefault();
                setSelected(tabs[index].id);
                document.getElementById(`${prefix}-${tabs[index].id}`)?.focus();
              }
            }}
          >
            {tab.label}
          </Button>
        ))}
      </div>
      {tabs.map((tab) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={`${prefix}-panel-${tab.id}`}
          aria-labelledby={`${prefix}-${tab.id}`}
          hidden={active !== tab.id}
        >
          {tab.content}
        </div>
      ))}
    </div>
  );
}
export function Toolbar({ children }: { children: React.ReactNode }) {
  return <div className="actions">{children}</div>;
}
export function Progress({
  value,
  total,
  label,
}: {
  value: number;
  total: number;
  label: string;
}) {
  return (
    <label className="rl-stack rl-progress">
      <span className="rl-progress-label" title={label}>{label}</span>
      <progress aria-label={label} value={value} max={total || 1} />
    </label>
  );
}
export function Pagination({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  const t = useUiText();
  return (
    <div className="actions">
      <Button
        disabled={offset === 0}
        onClick={() => onChange(Math.max(0, offset - limit))}
      >
        {t("common.previous")}
      </Button>
      <span>
        {total ? offset + 1 : 0}–{Math.min(offset + limit, total)} / {total}
      </span>
      <Button
        disabled={offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        {t("common.next")}
      </Button>
    </div>
  );
}
