// shadcn/ui patterns (MIT); Radix provides focus, keyboard and ARIA behavior.
import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import * as SwitchPrimitive from "@radix-ui/react-switch";
import * as SelectPrimitive from "@radix-ui/react-select";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import * as MenuPrimitive from "@radix-ui/react-dropdown-menu";
import { useUiText } from "./provider";
export { UiProvider, useUiText } from "./provider";
export * from "./extras";
export { useSplitPane } from "./useSplitPane";
import {
  Check,
  ChevronDown,
  ChevronUp,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  X,
  Loader2,
  AlertCircle,
  Plus,
  Minus,
} from "lucide-react";

export const cn = (...values: ClassValue[]) => twMerge(clsx(values));
const FieldContext = React.createContext<
  { id: string; errorId?: string; descriptionId?: string } | undefined
>(undefined);
const button = cva("button", {
  variants: {
    variant: {
      default: "button-default",
      primary: "button-primary",
      ghost: "button-ghost",
      danger: "button-danger",
      item: "button-item",
    },
    size: {
      default: "",
      icon: "button-icon",
      small: "button-small",
      large: "button-large",
    },
  },
  defaultVariants: { variant: "default", size: "default" },
});
export function Button({
  className,
  variant,
  size,
  children,
  ...props
}: React.ComponentPropsWithRef<"button"> & VariantProps<typeof button>) {
  return (
    <button
      type="button"
      className={cn(button({ variant, size }), className)}
      {...props}
    >
      {children}
    </button>
  );
}

export function Menu({
  label,
  icon,
  items,
  disabled = false,
  compact = false,
}: {
  label: string;
  icon?: React.ReactNode;
  disabled?: boolean;
  compact?: boolean;
  items: Array<{
    id: string;
    label: string;
    checked?: boolean;
    disabled?: boolean;
    onSelect: () => void;
  }>;
}) {
  const trigger = React.useRef<HTMLButtonElement>(null);
  return (
    <MenuPrimitive.Root modal={false}>
      <MenuPrimitive.Trigger asChild>
        <Button
          ref={trigger}
          className="dropdown-trigger"
          size={compact ? "icon" : undefined}
          aria-label={compact ? label : undefined}
          disabled={disabled}
        >
          {icon}
          {!compact && (
            <>
              <span className="control-value">{label}</span>
              <DropdownArrow />
            </>
          )}
        </Button>
      </MenuPrimitive.Trigger>
      <MenuPrimitive.Portal>
        <MenuPrimitive.Content
          className="popup-content menu-content"
          align="end"
          sideOffset={4}
          collisionPadding={8}
          onInteractOutside={(event) => {
            if (
              trigger.current?.contains(
                event.detail.originalEvent.target as Node,
              )
            )
              event.preventDefault();
          }}
        >
          {items.map((item) =>
            item.checked === undefined ? (
              <MenuPrimitive.Item
                className="popup-item menu-item"
                key={item.id}
                disabled={item.disabled}
                onSelect={item.onSelect}
              >
                <span className="control-value" title={item.label}>
                  {item.label}
                </span>
              </MenuPrimitive.Item>
            ) : (
              <MenuPrimitive.CheckboxItem
                className="popup-item menu-item menu-check-item"
                key={item.id}
                disabled={item.disabled}
                checked={item.checked}
                onCheckedChange={item.onSelect}
                onSelect={(event) => event.preventDefault()}
              >
                <span className="popup-check">
                  <MenuPrimitive.ItemIndicator>
                    <Check size={14} />
                  </MenuPrimitive.ItemIndicator>
                </span>
                <span className="control-value" title={item.label}>
                  {item.label}
                </span>
              </MenuPrimitive.CheckboxItem>
            ),
          )}
        </MenuPrimitive.Content>
      </MenuPrimitive.Portal>
    </MenuPrimitive.Root>
  );
}
function DropdownArrow() {
  return (
    <ChevronDown
      className="dropdown-arrow"
      size={14}
      strokeWidth={1.75}
      aria-hidden="true"
    />
  );
}
export { NumberInput } from "./NumberInput";

export function ReadOnlyText({ value, multiline = false, className, ...props }:
  React.ComponentPropsWithoutRef<"div"> & { value: string; multiline?: boolean }) {
  const field = React.useContext(FieldContext);
  return (
    <div
      {...props}
      id={props.id ?? field?.id}
      role="textbox"
      aria-readonly="true"
      aria-multiline={multiline || undefined}
      aria-labelledby={props["aria-labelledby"] ??
        (props["aria-label"] ? undefined : field && `${field.id}-label`)}
      aria-describedby={props["aria-describedby"] ?? field?.descriptionId}
      className={cn("readonly-text", multiline && "readonly-text-multiline", className)}
    >
      {value}
    </div>
  );
}

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement> & { unit?: string }
>(({ unit, ...props }, ref) => {
  const field = React.useContext(FieldContext);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const unitId = React.useId();
  React.useImperativeHandle(ref, () => inputRef.current!, []);
  const input = (
    <input
      ref={inputRef}
      {...props}
      id={props.id ?? field?.id}
      aria-labelledby={
        props["aria-labelledby"] ??
        (props["aria-label"] ? undefined : field && `${field.id}-label`)
      }
      aria-invalid={
        props["aria-invalid"] ?? (field?.errorId ? true : undefined)
      }
      aria-describedby={
        [props["aria-describedby"] ?? field?.descriptionId, unit && unitId]
          .filter(Boolean)
          .join(" ") || undefined
      }
      className={cn("input", props.className)}
    />
  );
  if (props.type !== "number") return input;
  const step = (direction: number) => {
    const element = inputRef.current!;
    element.stepUp(direction);
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.focus();
  };
  const value =
    props.value === "" || props.value == null ? undefined : Number(props.value);
  return (
    <div className="number-input">
      {input}
      {unit && (
        <span className="input-unit" id={unitId}>
          {unit}
        </span>
      )}
      <span className="number-stepper">
        {[1, -1].map((direction) => (
          <Button
            key={direction}
            variant="ghost"
            aria-label={`${props["aria-label"] ?? ""} ${direction > 0 ? "+" : "−"}`.trim()}
            disabled={
              props.disabled ||
              props.readOnly ||
              (value !== undefined &&
                (direction > 0
                  ? props.max !== undefined && value >= Number(props.max)
                  : props.min !== undefined && value <= Number(props.min)))
            }
            onClick={() => step(direction)}
          >
            {direction > 0 ? (
              <ChevronUp size={12} />
            ) : (
              <ChevronDown size={12} />
            )}
          </Button>
        ))}
      </span>
    </div>
  );
});
export function Textarea(props: React.ComponentPropsWithRef<"textarea">) {
  const field = React.useContext(FieldContext);
  return (
    <textarea
      {...props}
      id={props.id ?? field?.id}
      aria-labelledby={
        props["aria-labelledby"] ??
        (props["aria-label"] ? undefined : field && `${field.id}-label`)
      }
      aria-invalid={
        props["aria-invalid"] ?? (field?.errorId ? true : undefined)
      }
      aria-describedby={props["aria-describedby"] ?? field?.descriptionId}
      className={cn("input textarea", props.className)}
    />
  );
}
export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  const field = React.useContext(FieldContext);
  return (
    <SwitchPrimitive.Root
      className="switch"
      id={field?.id}
      aria-describedby={field?.descriptionId}
      checked={checked}
      onCheckedChange={onChange}
      aria-label={label}
      disabled={disabled}
    >
      <SwitchPrimitive.Thumb className="switch-thumb" />
    </SwitchPrimitive.Root>
  );
}
export function Select({
  value,
  onChange,
  options,
  label,
  disabled,
  id,
  displayValue,
}: {
  value: string;
  onChange: (value: string) => void;
  options: Array<{
    value: string;
    label: string;
    description?: string;
    disabled?: boolean;
  }>;
  label: string;
  disabled?: boolean;
  id?: string;
  displayValue?: string;
}) {
  const field = React.useContext(FieldContext);
  return (
    <SelectPrimitive.Root
      value={value || "__empty"}
      onValueChange={(value) => onChange(value === "__empty" ? "" : value)}
      disabled={disabled}
    >
      <SelectPrimitive.Trigger
        id={id ?? field?.id}
        aria-invalid={field?.errorId ? true : undefined}
        aria-describedby={field?.descriptionId}
        aria-label={label}
        className="button dropdown-trigger select-trigger"
      >
        <SelectPrimitive.Value className="control-value">
          {displayValue}
        </SelectPrimitive.Value>
        <SelectPrimitive.Icon>
          <DropdownArrow />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          className="popup-content select-content"
          position="popper"
          sideOffset={4}
          collisionPadding={8}
        >
          <SelectPrimitive.Viewport className="popup-viewport">
            {options.map((option) => (
              <SelectPrimitive.Item
                key={option.value || "__empty"}
                value={option.value || "__empty"}
                className="popup-item select-item"
                disabled={option.disabled}
                textValue={option.label}
              >
                <SelectPrimitive.ItemText>
                  <span
                    className="control-value"
                    title={[option.label, option.description]
                      .filter(Boolean)
                      .join(" · ")}
                  >
                    {option.label}
                    {option.description && (
                      <span className="select-option-description">
                        {option.description}
                      </span>
                    )}
                  </span>
                </SelectPrimitive.ItemText>
                <SelectPrimitive.ItemIndicator className="popup-check">
                  <Check size={14} />
                </SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}
export function ManagedSelect({
  value,
  options,
  onSelect,
  onAdd,
  onRemove,
  label,
  disabled,
  error,
  messages,
  className,
  removeIcon = <Minus size={14} />,
  closeOnRemove = false,
}: {
  value: string;
  options: Array<{
    value: string;
    label?: string;
    removable: boolean;
    disabled?: boolean;
  }>;
  onSelect: (value: string) => Promise<boolean>;
  onRemove: (value: string) => Promise<boolean>;
  label: string;
  disabled?: boolean;
  error?: string;
  className?: string;
  removeIcon?: React.ReactNode;
  closeOnRemove?: boolean;
} & (
  | {
      onAdd: (value: string) => Promise<boolean>;
      messages: {
        add: string;
        remove: string;
        value: string;
        exists: string;
        choose: string;
        title: string;
        cancel: string;
      };
    }
  | { onAdd?: never; messages: { remove: string; choose: string } }
)) {
  const field = React.useContext(FieldContext);
  const trigger = React.useRef<HTMLButtonElement>(null);
  const addInput = React.useRef<HTMLInputElement>(null);
  const pendingAdd = React.useRef(false);
  const pendingRemove = React.useRef<string | null>(null);
  const addMessages = "add" in messages ? messages : undefined;
  const id = React.useId();
  const [open, setOpen] = React.useState(false);
  const [adding, setAdding] = React.useState(false);
  const [draft, setDraft] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const closeAdd = () => {
    setAdding(false);
    requestAnimationFrame(() => trigger.current?.focus());
  };
  const candidate = draft.trim();
  const duplicate = options.some(
    (item) => item.value === candidate || item.label === candidate,
  );
  const selectedLabel =
    options.find((item) => item.value === value)?.label ?? value;
  const run = async (action: () => Promise<boolean>) => {
    setBusy(true);
    try {
      return await action();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={cn("managed-select", className)}>
      <MenuPrimitive.Root open={open} onOpenChange={setOpen} modal={false}>
        <MenuPrimitive.Trigger asChild>
          <button
            ref={trigger}
            type="button"
            id={id}
            className="button dropdown-trigger select-trigger"
            aria-label={label}
            aria-describedby={field?.descriptionId}
            disabled={disabled || busy}
          >
            <span className="control-value" title={selectedLabel}>
              {selectedLabel || messages.choose}
            </span>
            <DropdownArrow />
          </button>
        </MenuPrimitive.Trigger>
        <MenuPrimitive.Portal>
          <MenuPrimitive.Content
            className="popup-content menu-content managed-select-content"
            align="start"
            sideOffset={4}
            collisionPadding={8}
            onCloseAutoFocus={(event) => {
              if (pendingAdd.current) {
                event.preventDefault();
                pendingAdd.current = false;
                setAdding(true);
              } else if (pendingRemove.current !== null) {
                event.preventDefault();
                const value = pendingRemove.current;
                pendingRemove.current = null;
                void onRemove(value);
              }
            }}
          >
            <div className="managed-select-options">
              <MenuPrimitive.RadioGroup value={value}>
                {options.map((option) => (
                  <div key={option.value} className="managed-select-row">
                    <MenuPrimitive.RadioItem
                      className="popup-item menu-item"
                      value={option.value}
                      textValue={option.label ?? option.value}
                      disabled={busy || option.disabled}
                      onSelect={() => void run(() => onSelect(option.value))}
                    >
                      <span
                        className="control-value"
                        title={option.label ?? option.value}
                      >
                        {option.label ?? option.value}
                      </span>
                      <MenuPrimitive.ItemIndicator className="popup-check">
                        <Check size={14} />
                      </MenuPrimitive.ItemIndicator>
                    </MenuPrimitive.RadioItem>
                    {option.removable && (
                      <div className="managed-select-action">
                        <MenuPrimitive.Item
                          asChild
                          textValue={`${messages.remove} ${option.label ?? option.value}`}
                          disabled={busy}
                          onSelect={(event) => {
                            if (closeOnRemove) {
                              pendingRemove.current = option.value;
                            } else {
                              event.preventDefault();
                              void run(() => onRemove(option.value));
                            }
                          }}
                        >
                          <button
                            type="button"
                            className="popup-item managed-select-remove"
                            aria-label={`${messages.remove} ${option.label ?? option.value}`}
                          >
                            {removeIcon}
                          </button>
                        </MenuPrimitive.Item>
                      </div>
                    )}
                  </div>
                ))}
              </MenuPrimitive.RadioGroup>
            </div>
            {onAdd && addMessages && (
              <MenuPrimitive.Item
                className="popup-item managed-select-add"
                disabled={busy}
                onSelect={() => {
                  setDraft("");
                  pendingAdd.current = true;
                }}
              >
                <Plus size={14} />
                <span>{addMessages.add}</span>
              </MenuPrimitive.Item>
            )}
          </MenuPrimitive.Content>
        </MenuPrimitive.Portal>
      </MenuPrimitive.Root>
      {error && !adding && (
        <small role="alert" className="error-text">
          {error}
        </small>
      )}
      {onAdd && addMessages && (
        <Dialog
          open={adding}
          onOpenChange={(next) => {
            if (!busy) {
              if (!next) closeAdd();
              else setAdding(true);
            }
          }}
          title={addMessages.title}
          initialFocus={addInput}
        >
          <form
            className="managed-select-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (!candidate || duplicate || busy) return;
              void run(() => onAdd(candidate)).then((saved) => {
                if (saved) {
                  closeAdd();
                }
              });
            }}
          >
            <Field
              label={addMessages.value}
              error={duplicate ? addMessages.exists : error}
            >
              <Input
                ref={addInput}
                autoFocus
                disabled={busy}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
              />
            </Field>
            <div className="dialog-footer">
              <Button
                disabled={busy}
                onClick={() => {
                  closeAdd();
                }}
              >
                {addMessages.cancel}
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={!candidate || duplicate || busy}
              >
                {addMessages.add}
              </Button>
            </div>
          </form>
        </Dialog>
      )}
    </div>
  );
}

export function Tip({
  label,
  children,
  openOnClick = false,
}: {
  label: string;
  children: React.ReactNode;
  openOnClick?: boolean;
}) {
  const [open, setOpen] = React.useState(false);
  const active = React.useRef(false);
  const dismiss = React.useCallback(() => {
    active.current = false;
    setOpen(false);
  }, []);
  React.useEffect(() => {
    dismiss();
    window.addEventListener("blur", dismiss);
    document.addEventListener("visibilitychange", dismiss);
    return () => {
      window.removeEventListener("blur", dismiss);
      document.removeEventListener("visibilitychange", dismiss);
    };
  }, [label, dismiss]);
  return (
    <TooltipPrimitive.Root
      open={open}
      // A delayed Radix open may arrive after window blur or pointer down.
      onOpenChange={(value) => setOpen(value && active.current)}
      disableHoverableContent
    >
      <TooltipPrimitive.Trigger
        asChild
        onPointerEnter={(event) => {
          active.current = event.pointerType !== "touch";
        }}
        onPointerLeave={dismiss}
        onPointerDown={dismiss}
        onPointerCancel={dismiss}
        onClick={openOnClick ? (event) => {
          event.preventDefault();
          active.current = true;
          setOpen(true);
        } : dismiss}
        onBlur={dismiss}
        onFocus={(event) => {
          active.current = event.currentTarget.matches(":focus-visible");
          // Restoring a window's last clicked button is not keyboard navigation.
          if (!active.current) event.preventDefault();
        }}
      >
        {children}
      </TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content className="tooltip" sideOffset={6}>
          {label}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}
export function IconButton({
  label,
  children,
  ...props
}: React.ComponentProps<typeof Button> & { label: string }) {
  return (
    <Tip label={label}>
      <Button variant="ghost" size="icon" aria-label={label} {...props}>
        {children}
      </Button>
    </Tip>
  );
}
export function FieldHelp({ label, help }: { label: string; help: string }) {
  const t = useUiText();
  return (
    <Tip label={help} openOnClick>
      <Button variant="ghost" size="icon" className="field-help"
        aria-label={t("ui.field_help").replace("{field}", label)}>
        <CircleHelp size={14} />
      </Button>
    </Tip>
  );
}
export function PageHeader({
  title,
  actions,
}: {
  title: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <header className="page-header">
      <h1>{title}</h1>
      {actions && <div className="actions">{actions}</div>}
    </header>
  );
}
export function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h2 className="section-title">{children}</h2>;
}
export function Group({
  title,
  description,
  children,
  actions,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <section className="settings-group">
      <div className="group-header">
        <div className="group-heading">
          <SectionTitle>{title}</SectionTitle>
          {description && <p>{description}</p>}
        </div>
        {actions}
      </div>
      <div className="group-content">{children}</div>
    </section>
  );
}
export function Field({
  label,
  hint,
  help,
  children,
  error,
  wide = false,
}: {
  label: string;
  hint?: string;
  help?: string;
  children: React.ReactNode;
  error?: string;
  wide?: boolean;
}) {
  const id = React.useId();
  return (
    <div className={cn("field", wide && "field-wide")}>
      <div className="field-label" id={help ? undefined : `${id}-label`}>
        {help ? (
          <div className="field-label-heading">
            <span id={`${id}-label`}>{label}</span>
            <FieldHelp label={label} help={help} />
          </div>
        ) : <span>{label}</span>}
        {hint && <small id={`${id}-hint`}>{hint}</small>}
      </div>
      <FieldContext.Provider
        value={{
          id,
          errorId: error ? `${id}-error` : undefined,
          descriptionId:
            [hint && `${id}-hint`, error && `${id}-error`]
              .filter(Boolean)
              .join(" ") || undefined,
        }}
      >
        <div className="field-control">
          {children}
          {error && (
            <small id={`${id}-error`} role="alert" className="error-text">
              {error}
            </small>
          )}
        </div>
      </FieldContext.Provider>
    </div>
  );
}
export function Empty({
  icon,
  title,
  description,
  children,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="empty-state">
      {icon && <span className="empty-icon">{icon}</span>}
      <h2>{title}</h2>
      {description && <p>{description}</p>}
      {children}
    </div>
  );
}
export function Loading() {
  return (
    <div className="loading">
      <Loader2 size={20} className="spin" />
    </div>
  );
}
export function ErrorState(props: {
  message: string;
  retry?: () => void;
  onDismiss?: () => void;
}) {
  return <ErrorMessage key={props.message} {...props} />;
}
function ErrorMessage({
  message,
  retry,
  onDismiss,
}: {
  message: string;
  retry?: () => void;
  onDismiss?: () => void;
}) {
  const t = useUiText();
  const [dismissed, setDismissed] = React.useState(false);
  if (dismissed) return null;
  return (
    <div className="error-state" role="alert">
      <AlertCircle size={18} aria-hidden="true" />
      <span className="feedback-message">{message}</span>
      {retry && <Button onClick={retry}>{t("common.retry")}</Button>}
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("common.close")}
        title={t("common.close")}
        onClick={() => {
          setDismissed(true);
          onDismiss?.();
        }}
      >
        <X size={16} aria-hidden="true" />
      </Button>
    </div>
  );
}
export function ImagePreview({
  src,
  alt,
  closeLabel,
  children,
  onOpenChange,
  loading = false,
  error,
  onRetry,
  onPrevious,
  onNext,
  caption,
  actions,
  open: controlledOpen,
}: {
  src: string;
  alt: string;
  closeLabel: string;
  children?: React.ReactElement;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  onPrevious?: () => void;
  onNext?: () => void;
  caption?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  const t = useUiText();
  const [localOpen, setOpen] = React.useState(false);
  const open = controlledOpen ?? localOpen;
  const [attempt, setAttempt] = React.useState(0);
  const [failed, setFailed] = React.useState(false);
  const [imageSize, setImageSize] = React.useState<{
    width: number;
    height: number;
  }>();
  const [pixelRatio, setPixelRatio] = React.useState(window.devicePixelRatio);
  React.useEffect(() => {
    setFailed(false);
    setImageSize(undefined);
  }, [src]);
  React.useEffect(() => {
    if (!open) return;
    const resolution = window.matchMedia(`(resolution: ${pixelRatio}dppx)`);
    const update = () => setPixelRatio(window.devicePixelRatio);
    resolution.addEventListener("change", update);
    window.addEventListener("resize", update);
    return () => {
      resolution.removeEventListener("change", update);
      window.removeEventListener("resize", update);
    };
  }, [open, pixelRatio]);
  return (
    <DialogPrimitive.Root
      open={open}
      onOpenChange={(value) => {
        if (value) setPixelRatio(window.devicePixelRatio);
        setOpen(value);
        onOpenChange?.(value);
      }}
    >
      {children && (
        <DialogPrimitive.Trigger asChild>{children}</DialogPrimitive.Trigger>
      )}
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="dialog-overlay image-preview-overlay" />
        <DialogPrimitive.Content
          className="image-preview-content"
          aria-describedby={undefined}
          onKeyDown={(event) => {
            if (event.key === "ArrowLeft" && onPrevious) {
              event.preventDefault();
              onPrevious();
            }
            if (event.key === "ArrowRight" && onNext) {
              event.preventDefault();
              onNext();
            }
          }}
          style={
            imageSize
              ? {
                  // Limit physical display pixels, including system scaling.
                  width: `min(calc(100vw - 64px), calc((100vh - 64px) * ${imageSize.width / imageSize.height}), ${(imageSize.width * 2) / pixelRatio}px)`,
                }
              : { width: "min(640px, calc(100vw - 64px))" }
          }
        >
          <DialogPrimitive.Title className="sr-only">
            {alt}
          </DialogPrimitive.Title>
          {(loading || (!src && !error)) && (
            <div className="image-preview-status">
              <Loading />
            </div>
          )}
          {(error || failed) && (
            <ErrorState
              key={src + String(error) + attempt}
              message={error || t("common.image_failed")}
              retry={() => {
                setFailed(false);
                setAttempt((value) => value + 1);
                onRetry?.();
              }}
            />
          )}
          {onPrevious && (
            <Button
              className="image-preview-previous"
              size="icon"
              aria-label={t("common.previous")}
              onClick={onPrevious}
            >
              <ChevronLeft size={24} />
            </Button>
          )}
          {onNext && (
            <Button
              className="image-preview-next"
              size="icon"
              aria-label={t("common.next")}
              onClick={onNext}
            >
              <ChevronRight size={24} />
            </Button>
          )}
          <DialogPrimitive.Close asChild>
            <button
              type="button"
              className="image-preview-close"
              aria-label={closeLabel}
              style={
                imageSize
                  ? { aspectRatio: imageSize.width / imageSize.height }
                  : undefined
              }
            >
              {src && !error && (
                <img
                  key={src + attempt}
                  src={src || undefined}
                  alt={alt}
                  onError={() => setFailed(true)}
                  onLoad={(event) =>
                    setImageSize({
                      width: event.currentTarget.naturalWidth,
                      height: event.currentTarget.naturalHeight,
                    })
                  }
                />
              )}
            </button>
          </DialogPrimitive.Close>
          {(caption || actions) && (
            <div className="image-preview-footer">
              {caption && (
                <div className="image-preview-caption">{caption}</div>
              )}
              {actions && (
                <div className="image-preview-actions">{actions}</div>
              )}
            </div>
          )}
          <DialogPrimitive.Close asChild>
            <Button
              className="image-preview-dismiss"
              size="icon"
              aria-label={closeLabel}
            >
              <X size={18} />
            </Button>
          </DialogPrimitive.Close>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export function Checkbox(props: Omit<React.ComponentProps<"input">, "type">) {
  return (
    <span className="checkbox-control">
      <input {...props} type="checkbox" />
      <Check size={12} aria-hidden="true" />
    </span>
  );
}

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  initialFocus,
  className,
  dismissible = true,
}: {
  open: boolean;
  onOpenChange: (value: boolean) => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  initialFocus?: React.RefObject<HTMLElement | null>;
  className?: string;
  dismissible?: boolean;
}) {
  const t = useUiText();
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(value) => {
      if (value || dismissible) onOpenChange(value);
    }}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="dialog-overlay" />
        <DialogPrimitive.Content
          className={["dialog-content", className].filter(Boolean).join(" ")}
          onEscapeKeyDown={(event) => { if (!dismissible) event.preventDefault(); }}
          onPointerDownOutside={(event) => { if (!dismissible) event.preventDefault(); }}
          onInteractOutside={(event) => { if (!dismissible) event.preventDefault(); }}
          onOpenAutoFocus={(event) => {
            if (initialFocus?.current) {
              event.preventDefault();
              initialFocus.current.focus();
            }
          }}
        >
          <div className="dialog-heading">
            <DialogPrimitive.Title>{title}</DialogPrimitive.Title>
            <DialogPrimitive.Close asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t("common.close")}
                disabled={!dismissible}
              >
                <X size={16} />
              </Button>
            </DialogPrimitive.Close>
          </div>
          <DialogPrimitive.Description
            className={description ? "muted" : "sr-only"}
          >
            {description || title}
          </DialogPrimitive.Description>
          {children}
          {footer && <div className="dialog-footer">{footer}</div>}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
