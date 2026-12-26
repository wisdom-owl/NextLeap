import { useState } from "react";

/** A text with a button to copy it. `name` tells it apart from others like it. */
export function CopyLine({
  label,
  text,
  name = label,
  note = "",
}: {
  label: string;
  text: string;
  name?: string;
  note?: string;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <li>
      <div className="role-title">
        <div>
          <strong>{label}</strong>
          <p className="lines">{text}</p>
          {note && <p className="meta">{note}</p>}
        </div>
        <button
          type="button"
          className="secondary"
          aria-label={`Copy ${name}`}
          onClick={() => {
            void navigator.clipboard.writeText(text).then(() => setCopied(true));
          }}
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
    </li>
  );
}
