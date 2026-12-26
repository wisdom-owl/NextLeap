import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ProfilePage } from "./ProfilePage";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ProfilePage />
  </StrictMode>,
);
