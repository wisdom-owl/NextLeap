import { useEffect, useState } from "react";
import { getDetails, type DetailGroup } from "./api";
import { CopyLine } from "./components/CopyLine";

/** The user's details to copy, in a small window beside a form on another site. */
export function DetailsPage() {
  const [groups, setGroups] = useState<DetailGroup[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    const load = () => {
      getDetails().then(
        (found) => {
          setGroups(found);
          setError("");
        },
        (problem: Error) => setError(problem.message),
      );
    };
    load();
    // The profile may have changed while the user was in another window.
    window.addEventListener("focus", load);
    return () => window.removeEventListener("focus", load);
  }, []);

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = (groups ?? [])
    .map((group) => ({
      ...group,
      details: group.details.filter(({ label, text }) => {
        const all = `${group.title} ${label} ${text}`.toLowerCase();
        return words.every((word) => all.includes(word));
      }),
    }))
    .filter((group) => group.details.length > 0);

  return (
    <main className="page copying">
      <h1>Your details</h1>
      <p>Choose Copy, then paste into the form.</p>
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      <div className="field">
        <label htmlFor="find">Find a detail</label>
        <input
          id="find"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </div>
      {groups && shown.length === 0 && <p role="status">Nothing found.</p>}
      {shown.map(({ title, details }, number) => (
        <section key={`${number} ${title}`}>
          <h2>{title}</h2>
          <ul className="roles">
            {details.map(({ label, text, note }) => (
              // A changed text is a new line, so it isn't shown as copied.
              <CopyLine
                key={`${label} ${text}`}
                label={label}
                text={text}
                note={note}
                name={`${label}, ${title}`}
              />
            ))}
          </ul>
        </section>
      ))}
    </main>
  );
}

/** Open the details in a window of their own, or bring it to the front. */
export function openDetails() {
  window.open("/#details", "nextleap-details", "popup,width=420,height=760")?.focus();
}
