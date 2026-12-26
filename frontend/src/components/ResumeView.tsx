import type { ReactNode } from "react";
import type { Resume } from "../api";

/** The sections read from the resume. Empty ones are left out. */
export function ResumeView({ resume }: { resume: Resume }) {
  return (
    <section className="resume">
      <h2>From your resume</h2>
      <p>To change anything here, update your PDF and upload it again.</p>

      {resume.summary && (
        <Part title="Summary">
          <p>{resume.summary}</p>
        </Part>
      )}
      {resume.experience.length > 0 && (
        <Part title="Experience">
          {resume.experience.map((job, index) => (
            <article key={index}>
              <h4>{join(", ", job.title, job.company)}</h4>
              <p className="meta">
                {join(" · ", join(" – ", job.start, job.end), job.location)}
              </p>
              <Bullets items={job.highlights} />
              {job.projects.map((project, projectIndex) => (
                <div key={projectIndex}>
                  <h5>{project.name}</h5>
                  <Bullets items={project.highlights} />
                </div>
              ))}
            </article>
          ))}
        </Part>
      )}
      {resume.projects.length > 0 && (
        <Part title="Projects">
          {resume.projects.map((project, index) => (
            <article key={index}>
              <h4>{project.name}</h4>
              <p className="meta">
                {join(" · ", project.context, project.date)}{" "}
                {project.link && (
                  <a href={toUrl(project.link)} target="_blank" rel="noreferrer">
                    View project
                  </a>
                )}
              </p>
              <Bullets items={project.highlights} />
            </article>
          ))}
        </Part>
      )}
      {resume.skills.length > 0 && (
        <Part title="Skills">
          <dl>
            {resume.skills.map((skill, index) => (
              <div key={index}>
                <dt>{skill.group ?? "Other"}</dt>
                <dd>{skill.items.join(", ")}</dd>
              </div>
            ))}
          </dl>
        </Part>
      )}
      {resume.achievements.length > 0 && (
        <Part title="Achievements">
          <Bullets items={resume.achievements} />
        </Part>
      )}
      {resume.education.length > 0 && (
        <Part title="Education">
          {resume.education.map((school, index) => (
            <article key={index}>
              <h4>{join(", ", school.degree, school.institution)}</h4>
              <p className="meta">{join(" · ", school.date, school.grade)}</p>
              <Bullets items={school.notes} />
            </article>
          ))}
        </Part>
      )}
    </section>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="part">
      <h3>{title}</h3>
      <div>{children}</div>
    </div>
  );
}

function Bullets({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <ul>
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  );
}

function join(separator: string, ...parts: (string | null)[]): string {
  return parts.filter(Boolean).join(separator);
}

/** Only ever link to a website, whatever text the resume had. */
function toUrl(link: string): string {
  return /^https?:\/\//i.test(link) ? link : `https://${link}`;
}
