import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { ToastProvider } from "./lib/toast";
import { AuthGate } from "./lib/auth";
import { applyAccent, applyMotion, useSettings } from "./store/settingsStore";
import "./index.css";
import "./theme.css";
import { registerServiceWorker } from "./lib/registerSW";

registerServiceWorker();

// Apply the persisted accent and motion preference synchronously, before
// first paint, so a non-default preset doesn't flash the default styling
// (or run a frame of ambient animation) on load.
applyAccent(useSettings.getState().accent);
applyMotion(useSettings.getState().motion);

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <AuthGate>
          <App />
        </AuthGate>
      </ToastProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
