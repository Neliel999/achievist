import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { MotionConfig } from "motion/react";
import { QueryClientProvider } from "@tanstack/react-query";
import App from "./App";
import { queryClient } from "./lib/queryClient";
import { ToastProvider } from "./lib/toast";
import { AuthGate } from "./lib/auth";
import { useMotionReduced } from "./lib/motion";
import { applyAccent, applyMotion, useSettings } from "./store/settingsStore";
import "./index.css";
import "./theme.css";
import { registerServiceWorker } from "./lib/registerSW";

registerServiceWorker();

// Apply the persisted accent and motion preference synchronously, before
// first paint, so a non-default preset doesn't flash the default styling
// (or run a frame of ambient animation) on load. The OS media query is
// folded in so an OS-level prefers-reduced-motion behaves like "reduced".
applyAccent(useSettings.getState().accent);
applyMotion(
  useSettings.getState().motion,
  window.matchMedia("(prefers-reduced-motion: reduce)").matches,
);

/** Root MotionConfig: covers the login screen and toasts too, not just App. */
function MotionProvider({ children }: { children: React.ReactNode }) {
  const reduced = useMotionReduced();
  return <MotionConfig reducedMotion={reduced ? "always" : "never"}>{children}</MotionConfig>;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <MotionProvider>
        <BrowserRouter>
          <ToastProvider>
            <AuthGate>
              <App />
            </AuthGate>
          </ToastProvider>
        </BrowserRouter>
      </MotionProvider>
    </QueryClientProvider>
  </React.StrictMode>,
);
