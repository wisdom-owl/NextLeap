import { useEffect, useState } from "react";
import { ApplicationsPage } from "./ApplicationsPage";
import { ApplyPage } from "./ApplyPage";
import { BatchPage } from "./BatchPage";
import { JobsPage } from "./JobsPage";
import { ProfilePage } from "./ProfilePage";
import { ReportPage } from "./ReportPage";

const PAGES = {
  "#profile": "Profile",
  "#jobs": "Jobs",
  "#batch": "Batch",
  "#apply": "Apply",
  "#applications": "Applications",
  "#report": "Report",
};

/** All pages stay loaded, so switching between them loses nothing. */
export function App() {
  const [page, setPage] = useState(currentPage);
  // The job chosen on the Jobs page. The number tells a second choice apart.
  const [chosen, setChosen] = useState({ link: "", number: 0 });

  useEffect(() => {
    const update = () => setPage(currentPage());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  return (
    <>
      <nav aria-label="Pages">
        <div className="page">
          <span className="brand">NextLeap</span>
          {Object.entries(PAGES).map(([hash, name]) => (
            <a key={hash} href={hash} aria-current={page === hash ? "page" : undefined}>
              {name}
            </a>
          ))}
        </div>
      </nav>
      <div hidden={page !== "#profile"}>
        <ProfilePage />
      </div>
      <div hidden={page !== "#jobs"}>
        <header>
          <div className="page">
            <h1>Jobs for you</h1>
            <p>Open jobs that match your roles, location and experience.</p>
          </div>
        </header>
        <JobsPage
          visible={page === "#jobs"}
          onApply={(link) => {
            setChosen(({ number }) => ({ link, number: number + 1 }));
            window.location.hash = "#apply";
          }}
          onPrepare={() => {
            window.location.hash = "#batch";
          }}
        />
      </div>
      <div hidden={page !== "#batch"}>
        <header>
          <div className="page">
            <h1>Your batch</h1>
            <p>NextLeap prepares the forms. You review them in one sitting.</p>
          </div>
        </header>
        <BatchPage visible={page === "#batch"} />
      </div>
      <div hidden={page !== "#apply"}>
        <header>
          <div className="page">
            <h1>Apply for a job</h1>
            <p>NextLeap fills the form. You review it and press Submit.</p>
          </div>
        </header>
        <ApplyPage key={chosen.number} startWith={chosen.link} />
      </div>
      <div hidden={page !== "#applications"}>
        <header>
          <div className="page">
            <h1>Your applications</h1>
            <p>Every job you opened a form for, and what came of it.</p>
          </div>
        </header>
        <ApplicationsPage visible={page === "#applications"} />
      </div>
      <div hidden={page !== "#report"}>
        <header>
          <div className="page">
            <h1>Nightly report</h1>
            <p>NextLeap finds jobs and prepares forms while you do something else.</p>
          </div>
        </header>
        <ReportPage visible={page === "#report"} />
      </div>
    </>
  );
}

function currentPage(): string {
  return window.location.hash in PAGES ? window.location.hash : "#profile";
}
