import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@rbe/orgme-ui/styles.css";
import { App } from "./App";
import "./page.css";
import "./styles.css";

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
