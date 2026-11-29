import React from "react";
import { Input } from "./index";

/** Numeric drafts stay editable; consumers only receive valid, finite values. */
export function NumberInput({
  value,
  onValueChange,
  onValidityChange,
  invalidMessage,
  ...props
}: Omit<
  React.InputHTMLAttributes<HTMLInputElement>,
  "value" | "onChange" | "type"
> & {
  value: number;
  onValueChange: (value: number) => void;
  onValidityChange?: (valid: boolean) => void;
  invalidMessage: string;
}) {
  const [draft, setDraft] = React.useState(String(value));
  const [invalid, setInvalid] = React.useState(false);
  const previous = React.useRef(value);
  const validity = React.useRef(onValidityChange);
  validity.current = onValidityChange;
  const errorId = React.useId();
  React.useEffect(() => {
    if (previous.current !== value) {
      previous.current = value;
      setDraft(String(value));
      setInvalid(false);
      validity.current?.(true);
    }
  }, [value]);
  React.useEffect(() => () => validity.current?.(true), []);
  return (
    <div className="rl-number-field compact-control">
      <Input
        {...props}
        type="number"
        value={draft}
        aria-invalid={invalid || props["aria-invalid"]}
        aria-describedby={
          [props["aria-describedby"], invalid && errorId]
            .filter(Boolean)
            .join(" ") || undefined
        }
        onChange={(event) => {
          const text = event.target.value;
          const valid =
            text !== "" &&
            Number.isFinite(Number(text)) &&
            event.target.validity.valid;
          setDraft(text);
          setInvalid(!valid);
          validity.current?.(valid);
          if (valid) {
            previous.current = Number(text);
            onValueChange(Number(text));
          }
        }}
      />
      {invalid && (
        <span id={errorId} role="alert" className="field-error">
          {invalidMessage}
        </span>
      )}
    </div>
  );
}
