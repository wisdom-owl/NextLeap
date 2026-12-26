import { type KeyboardEvent, useState } from "react";
import type { Role, Search } from "../api";

interface Props {
  value: Search;
  experienceMonths: number | null;
  outdated: boolean;
  unsaved: boolean;
  suggesting: boolean;
  onChange: (value: Search) => void;
  onSuggest: () => void;
}

export function RolesForm({
  value,
  experienceMonths,
  outdated,
  unsaved,
  suggesting,
  onChange,
  onSuggest,
}: Props) {
  const [newTitle, setNewTitle] = useState("");
  const title = newTitle.trim();
  const exists = value.roles.some((role) => isSame(role.title, title));

  function add() {
    if (!title || exists) return;
    onChange({
      ...value,
      roles: [
        ...value.roles,
        { title, similar_titles: [], evidence: [], added_by: "you" },
      ],
      removed: value.removed.filter((removed) => !isSame(removed, title)),
    });
    setNewTitle("");
  }

  function remove(role: Role) {
    onChange({
      ...value,
      roles: value.roles.filter((other) => other !== role),
      removed: [...value.removed, role.title],
    });
  }

  function addOnEnter(event: KeyboardEvent) {
    if (event.key !== "Enter") return;
    // Enter would otherwise save the whole page.
    event.preventDefault();
    add();
  }

  return (
    <section>
      <h2>Roles to search for</h2>
      <p>{describeExperience(experienceMonths)}</p>
      {outdated && (
        <p className="notice warning">
          These roles came from an earlier resume. Suggest again to update them.
        </p>
      )}
      {value.roles.length === 0 && (
        <p>No roles yet. Get suggestions from your resume, or add your own.</p>
      )}
      <ul className="roles">
        {value.roles.map((role) => (
          <li key={role.title}>
            <div className="role-title">
              <h3>{role.title}</h3>
              <button
                type="button"
                className="secondary"
                aria-label={`Remove ${role.title}`}
                onClick={() => remove(role)}
              >
                Remove
              </button>
            </div>
            {role.added_by === "you" && <p className="meta">Added by you</p>}
            {role.similar_titles.length > 0 && (
              <p>Also searches for {role.similar_titles.join(", ")}</p>
            )}
            {role.evidence.length > 0 && (
              <details>
                <summary>Why this role</summary>
                <ul>
                  {role.evidence.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </details>
            )}
          </li>
        ))}
      </ul>
      {value.removed.length > 0 && (
        <p className="meta">
          Won't be suggested again: {value.removed.join(", ")}. Add a role to bring it
          back.
        </p>
      )}
      <div className="upload">
        <div className="field">
          <label htmlFor="new-role">Add a role</label>
          <input
            id="new-role"
            value={newTitle}
            onChange={(event) => setNewTitle(event.target.value)}
            onKeyDown={addOnEnter}
          />
        </div>
        <button
          type="button"
          className="secondary"
          disabled={!title || exists}
          onClick={add}
        >
          Add
        </button>
        <button type="button" disabled={unsaved} onClick={onSuggest}>
          {suggesting ? "Suggesting…" : "Suggest roles"}
        </button>
      </div>
      {exists && title && <small>{title} is already in the list.</small>}
      {unsaved && <small>Save your changes before getting suggestions.</small>}
    </section>
  );
}

function describeExperience(months: number | null): string {
  if (months === null) {
    return (
      "Your total experience couldn't be worked out, because a job date in your " +
      "resume is missing or unclear."
    );
  }
  if (months === 0) return "No work experience found in your resume.";
  const parts = [plural(Math.floor(months / 12), "year"), plural(months % 12, "month")];
  return `About ${parts.filter(Boolean).join(" ")} of experience.`;
}

function plural(count: number, unit: string): string {
  return count === 0 ? "" : `${count} ${unit}${count === 1 ? "" : "s"}`;
}

function isSame(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}
