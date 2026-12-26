import { useEffect, useState } from "react";
import { ApplyPage } from "./ApplyPage";
import { ProfilePage } from "./ProfilePage";

const PAGES = { "#profile": "Profile", "#apply": "Apply" };

/** Both pages stay loaded, so switching between them loses nothing. */
export function App() {
  const [page, setPage] = useState(currentPage);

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
      <div hidden={page !== "#apply"}>
        <header>
          <div className="page">
            <h1>Apply for a job</h1>
            <p>NextLeap fills the form. You review it and press Submit.</p>
          </div>
        </header>
        <ApplyPage />
      </div>
    </>
  );
}

function currentPage(): string {
  return window.location.hash in PAGES ? window.location.hash : "#profile";
}
