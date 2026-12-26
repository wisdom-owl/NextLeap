import type { Personal } from "../api";
import { LinesField, TextField } from "./fields";

interface Props {
  value: Personal;
  onChange: (value: Personal) => void;
}

export function ContactForm({ value, onChange }: Props) {
  return (
    <section>
      <h2>Contact</h2>
      <div className="fields">
        <TextField
          label="Name"
          autoComplete="name"
          value={value.name}
          onChange={(name) => onChange({ ...value, name })}
        />
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          value={value.email}
          onChange={(email) => onChange({ ...value, email })}
        />
        <TextField
          label="Phone"
          type="tel"
          autoComplete="tel"
          value={value.phone}
          onChange={(phone) => onChange({ ...value, phone })}
        />
        <LinesField
          label="Links"
          hint="One per line"
          value={value.links}
          onChange={(links) => onChange({ ...value, links })}
        />
      </div>
    </section>
  );
}
