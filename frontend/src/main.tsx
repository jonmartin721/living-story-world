import "@fontsource-variable/figtree/index.css";
import "@fontsource-variable/literata/opsz.css";
import "@fontsource-variable/literata/wght-italic.css";
import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { applySavedColors } from "./shared/colors";
import "./styles/base.css";
import "./styles/library.css";
import "./styles/reader.css";
import "./styles/forms.css";

applySavedColors();
window.history.scrollRestoration = "manual";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
