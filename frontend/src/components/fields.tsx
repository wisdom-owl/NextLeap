import { type InputHTMLAttributes, useId } from "react";

interface FieldProps<T> {
  label: string;
  hint?: string;
  value: T;
  onChange: (value: T) => void;
}

interface TextFieldProps extends FieldProps<string | null> {
  type?: "text" | "email" | "tel" | "number" | "date";
  autoComplete?: string;
}

export function TextField({
  label,
  hint,
  value,
  onChange,
  type = "text",
  autoComplete,
}: TextFieldProps) {
  return (
    <InputField
      label={label}
      hint={hint}
      type={type}
      step={type === "number" ? "any" : undefined}
      autoComplete={autoComplete}
      value={value ?? ""}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

interface NumberFieldProps extends FieldProps<number | null> {
  max: number;
  step?: number | "any";
}

export function NumberField({
  label,
  hint,
  value,
  onChange,
  max,
  step = 1,
}: NumberFieldProps) {
  return (
    <InputField
      label={label}
      hint={hint}
      type="number"
      min={0}
      max={max}
      step={step}
      value={value ?? ""}
      onChange={(event) =>
        onChange(event.target.value === "" ? null : Number(event.target.value))
      }
    />
  );
}

/** A choice of any number of options. */
export function ChecksField({
  label,
  hint,
  value,
  onChange,
  options,
}: FieldProps<string[]> & { options: readonly string[] }) {
  return (
    <fieldset className="field wide checks">
      <legend>{label}</legend>
      {hint && <small>{hint}</small>}
      {options.map((option) => (
        <label key={option}>
          <input
            type="checkbox"
            checked={value.includes(option)}
            onChange={(event) =>
              onChange(
                event.target.checked
                  ? [...value, option]
                  : value.filter((chosen) => chosen !== option),
              )
            }
          />
          {option}
        </label>
      ))}
    </fieldset>
  );
}

/** Longer text, written over several lines. */
export function LongTextField({
  label,
  hint,
  value,
  onChange,
}: FieldProps<string | null>) {
  const id = useId();
  return (
    <div className="field wide">
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        rows={5}
        aria-describedby={hint && `${id}-hint`}
        value={value ?? ""}
        onChange={(event) => onChange(event.target.value)}
      />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

/** A list of values, entered one per line. */
export function LinesField({ label, hint, value, onChange }: FieldProps<string[]>) {
  const id = useId();
  return (
    <div className="field wide">
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        rows={Math.max(2, value.length)}
        aria-describedby={hint && `${id}-hint`}
        value={value.join("\n")}
        onChange={(event) => onChange(event.target.value.split("\n"))}
      />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

interface SelectFieldProps<T extends string> extends FieldProps<T | null> {
  options: readonly T[];
  /** What choosing nothing is called. */
  empty?: string;
}

export function SelectField<T extends string>({
  label,
  hint,
  value,
  onChange,
  options,
  empty = "Not answered",
}: SelectFieldProps<T>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        aria-describedby={hint && `${id}-hint`}
        value={value ?? ""}
        onChange={(event) => onChange((event.target.value || null) as T | null)}
      >
        <option value="">{empty}</option>
        {options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

function InputField({
  label,
  hint,
  ...input
}: { label: string; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        aria-describedby={hint && `${id}-hint`}
        // Scrolling the page would otherwise change a number without being noticed.
        onWheel={(event) => event.currentTarget.blur()}
        {...input}
      />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}
