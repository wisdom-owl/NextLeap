import { type FormEvent, useEffect, useState } from "react";
import {
  type Editable,
  getProfile,
  type Profile,
  saveProfile,
  uploadResume,
} from "./api";
import { ContactForm } from "./components/ContactForm";
import { DetailsForm } from "./components/DetailsForm";
import { ResumeUpload } from "./components/ResumeUpload";
import { ResumeView } from "./components/ResumeView";

const REPLACE_QUESTION =
  "Replace your contact information and resume sections with this resume? " +
  "What you entered under Your details is kept.";

export function ProfilePage() {
  const [loading, setLoading] = useState(true);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<Editable | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [busy, setBusy] = useState<"uploading" | "saving" | null>(null);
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
  async function run(action: "uploading" | "saving", task: () => Promise<void>) {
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
      // Keep details that were typed but not saved yet.
      setDraft((current) => ({
        personal: result.profile.personal,
        details: current?.details ?? result.profile.details,
      }));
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
          <p className="brand">NextLeap</p>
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
            hasProfile={profile !== null}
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
            <ResumeView resume={profile.resume} />
          </>
        )}
      </main>
    </>
  );
}

/** Trim text, and drop the empty lines and blanks left while typing. */
function clean({ personal, details }: Editable): Editable {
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
  };
}

function trim(text: string | null): string | null {
  return text?.trim() || null;
}

function trimAll(lines: string[]): string[] {
  return lines.map((line) => line.trim()).filter(Boolean);
}

function isSame(a: Editable, b: Editable): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
