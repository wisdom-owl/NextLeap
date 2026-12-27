import { type KeyboardEvent, useState } from "react";
import type { Rating, Role, Search } from "../api";

interface Props {
  value: Search;
  experienceMonths: number | null;
  outdated: boolean;
  unsaved: boolean;
  suggesting: boolean;
  rating: boolean;
  onChange: (value: Search) => void;
  onAdd: (title: string) => void;
  onSuggest: () => void;
}

export function RolesForm({
  value,
  experienceMonths,
  outdated,
  unsaved,
  suggesting,
  rating,
  onChange,
  onAdd,
  onSuggest,
}: Props) {
  const [newTitle, setNewTitle] = useState("");
  const title = newTitle.trim();
  const exists = value.roles.some((role) => isSameTitle(role.title, title));

  function add() {
    if (!title || exists) return;
    onAdd(title);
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
      {value.roles.some((role) => role.rating) && (
        <p className="meta">
          The match compares your resume with the skills these jobs usually ask for,
          according to the AI. It is a guide: it doesn't change which jobs you see.
        </p>
      )}
      {!rating && value.roles.some((role) => !role.rating) && (
        <p className="meta">Choose Suggest roles to rate the roles without a match.</p>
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
            {role.rating && <Match rating={role.rating} />}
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
          {rating ? "Rating…" : "Add"}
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

function Match({ rating }: { rating: Rating }) {
  return (
    <>
      <p>
        <strong className={`match ${rating.level.toLowerCase()}`}>
          {rating.level} match
        </strong>
      </p>
      {rating.has.length > 0 && <p>In your resume: {rating.has.join(", ")}</p>}
      {rating.missing.length > 0 && <p>Not found: {rating.missing.join(", ")}</p>}
    </>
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

export function isSameTitle(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}
