import { type FormEvent, useState } from "react";
import type { Profile } from "../api";
import { showMoment } from "../dates";

interface Props {
  profile: Profile | null;
  busy: boolean;
  uploading: boolean;
  onUpload: (file: File) => void;
}

export function ResumeUpload({ profile, busy, uploading, onUpload }: Props) {
  const [file, setFile] = useState<File | null>(null);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (file) onUpload(file);
  }

  return (
    <section>
      <h2>{profile ? "Update your resume" : "Add your resume"}</h2>
      {profile?.resume_updated_at && (
        <p className="meta">
          Current resume: {profile.resume_name && <strong>{profile.resume_name}</strong>}
          {profile.resume_name && ", "}uploaded {showMoment(profile.resume_updated_at)}
        </p>
      )}
      <form className="upload" onSubmit={submit}>
        <div className="field">
          <label htmlFor="resume-file">Resume (PDF, up to 5 MB)</label>
          <input
            id="resume-file"
            type="file"
            accept="application/pdf,.pdf"
            disabled={busy}
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </div>
        <button disabled={!file || busy}>
          {uploading ? "Reading…" : "Upload resume"}
        </button>
      </form>
      <p role="status">
        {uploading && "Reading your resume. This usually takes a few seconds."}
      </p>
      <small>
        Your resume text is sent to Groq to sort it into sections. Your name, email,
        phone and links are removed first.
      </small>
    </section>
  );
}
