import { type FormEvent, useEffect, useState } from "react";
import {
  AUTOINTERNSHIP_URL,
  type Editable,
  getProfile,
  type Profile,
  rateRole,
  saveProfile,
  type Role,
  type Search,
  suggestRoles,
  uploadResume,
} from "./api";
import { ContactForm } from "./components/ContactForm";
import { DetailsForm } from "./components/DetailsForm";
import { ResumeUpload } from "./components/ResumeUpload";
import { ResumeView } from "./components/ResumeView";
import { isSameTitle, RolesForm } from "./components/RolesForm";

const REPLACE_QUESTION =
  "Replace your contact information and resume sections with this resume? " +
  "Your details and roles are kept.";

type Action = "uploading" | "suggesting" | "rating" | "saving";

export function ProfilePage() {
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<Editable | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [busy, setBusy] = useState<Action | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getProfile()
      .then((loaded) => {
        setProfile(loaded);
        setDraft(loaded);
      })
      .catch((reason: Error) => setError(reason.message))
      .finally(() => setLoading(false));
  }, []);

  const unsaved =
    profile !== null && draft !== null && !isSame(clean(draft), clean(profile));

  useEffect(() => {
    if (!unsaved) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  function edit(change: Partial<Editable>) {
    setDraft((current) => current && { ...current, ...change });
    setSaved(false);
  }

  /** Run one request at a time, and show its error if it fails. */
  async function run(action: Action, task: () => Promise<void>) {
    setBusy(action);
    setError("");
    setSaved(false);
    try {
      await task();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function upload(file: File) {
    if (profile && !window.confirm(REPLACE_QUESTION)) return;
    void run("uploading", async () => {
      const result = await uploadResume(file);
      setProfile(result.profile);
      setWarnings(result.warnings);
      // Keep details and roles that were changed but not saved yet.
      setDraft((current) => ({
        personal: result.profile.personal,
        details: current?.details ?? result.profile.details,
        search: current?.search ?? result.profile.search,
      }));
    });
  }

  function suggest() {
    void run("suggesting", async () => {
      const result = await suggestRoles();
      setProfile(result);
      setDraft(result);
    });
  }

  /** Add the role at once, so that it stays if the rating fails. */
  function addRole(title: string) {
    if (!draft) return;
    const { roles, removed, ...rest } = draft.search;
    const others = removed.filter((other) => !isSameTitle(other, title));
    const added: Role = {
      title,
      similar_titles: [],
      evidence: [],
      added_by: "you",
      rating: null,
    };
    const show = (role: Role) =>
      edit({ search: { ...rest, roles: [...roles, role], removed: others } });
    show(added);
    void run("rating", async () => {
      const rated = await rateRole(title);
      const taken = [
        ...others,
        ...roles.flatMap((role) => [role.title, ...role.similar_titles]),
      ];
      show({
        ...rated,
        similar_titles: rated.similar_titles.filter(
          (similar) => !taken.some((other) => isSameTitle(other, similar)),
        ),
      });
    });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    void run("saving", async () => {
      const result = await saveProfile(clean(draft));
      setProfile(result);
      setDraft(result);
      setSaved(true);
    });
  }

  return (
    <>
      <header>
        <div className="page">
          <h1>{profile?.personal.name ?? "Your profile"}</h1>
          <p>
            {profile
              ? "Check what came from your resume, then add what job forms will ask for."
              : "Upload your resume to get started."}
          </p>
        </div>
      </header>
      <main className="page">
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
        {loading ? (
          <p>Loading your profile…</p>
        ) : (
          <ResumeUpload
            profile={profile}
            busy={busy !== null}
            uploading={busy === "uploading"}
            onUpload={upload}
          />
        )}
        {warnings.length > 0 && (
          <section className="notice warning" role="status">
            <h2>Please check</h2>
            <p>These parts don't match your resume exactly:</p>
            <ul>
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </section>
        )}
        {profile && draft && (
          <>
            <form onSubmit={save}>
              <fieldset className="plain" disabled={busy !== null}>
                <ContactForm
                  value={draft.personal}
                  onChange={(personal) => edit({ personal })}
                />
                <DetailsForm
                  value={draft.details}
                  onChange={(details) => edit({ details })}
                />
                <RolesForm
                  value={draft.search}
                  experienceMonths={profile.experience_months}
                  outdated={isOutdated(draft.search, profile)}
                  unsaved={unsaved}
                  suggesting={busy === "suggesting"}
                  rating={busy === "rating"}
                  onChange={(search) => edit({ search })}
                  onAdd={addRole}
                  onSuggest={suggest}
                />
              </fieldset>
              <div className="save-bar">
                <p role="status">
                  {unsaved ? "You have unsaved changes." : saved ? "Saved." : ""}
                </p>
                <button disabled={!unsaved || busy !== null}>
                  {busy === "saving" ? "Saving…" : "Save"}
                </button>
              </div>
            </form>
            <OtherSites unsaved={unsaved} />
            <ResumeView resume={profile.resume} />
          </>
        )}
      </main>
    </>
  );
}

/** Helps with the forms that NextLeap can't fill in. */
function OtherSites({ unsaved }: { unsaved: boolean }) {
  return (
    <section>
      <div className="role-title">
        <h2>Forms on other sites</h2>
        <a className="button" href={AUTOINTERNSHIP_URL} download>
          Download for AutoInternship
        </a>
      </div>
      <p>
        AutoInternship is a free browser extension that fills in forms on sites such as
        Workday. Install it from the{" "}
        <a
          href="https://chromewebstore.google.com/detail/autointernship/cdfkbdkmandhnmaejaknimdhepipbpin"
          target="_blank"
          rel="noreferrer"
        >
          Chrome Web Store
        </a>
        , which works in Edge too. On its profile page, choose Restore from backup, pick the
        downloaded file, and attach your resume. This replaces what you saved there before.
      </p>
      {unsaved && <p>Save your changes first, or the file won't have them.</p>}
    </section>
  );
}

/** Trim text, and drop the empty lines and blanks left while typing. */
function clean({ personal, details, search }: Editable): Editable {
  return {
    personal: {
      name: trim(personal.name),
      email: trim(personal.email),
      phone: trim(personal.phone),
      links: trimAll(personal.links),
    },
    details: {
      ...details,
      work_authorization: trim(details.work_authorization),
      preferred_locations: trimAll(details.preferred_locations),
    },
    search,
  };
}

function trim(text: string | null): string | null {
  return text?.trim() || null;
}

function trimAll(lines: string[]): string[] {
  return lines.map((line) => line.trim()).filter(Boolean);
}

/** Say whether the suggested roles came from an earlier resume. */
function isOutdated(search: Search, profile: Profile): boolean {
  return (
    search.roles.some((role) => role.added_by === "resume") &&
    search.suggested_from !== profile.resume_updated_at
  );
}

function isSame(a: Editable, b: Editable): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
