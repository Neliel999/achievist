import { afterEach, describe, expect, it } from "vitest";
import { applyMotion, useSettings } from "./settingsStore";

afterEach(() => {
  useSettings.getState().set({ motion: "full" });
  document.documentElement.removeAttribute("data-motion");
});

describe("applyMotion", () => {
  it('sets data-motion="reduced"/"off" on <html> for those preferences', () => {
    applyMotion("reduced");
    expect(document.documentElement.getAttribute("data-motion")).toBe("reduced");
    applyMotion("off");
    expect(document.documentElement.getAttribute("data-motion")).toBe("off");
  });

  it("removes the attribute for full when the OS allows motion", () => {
    applyMotion("full", false);
    expect(document.documentElement.getAttribute("data-motion")).toBeNull();
  });

  it("maps an OS-level prefers-reduced-motion to reduced when the preference is full", () => {
    applyMotion("full", true);
    expect(document.documentElement.getAttribute("data-motion")).toBe("reduced");
  });

  it("keeps an explicit preference over the OS setting", () => {
    applyMotion("off", true);
    expect(document.documentElement.getAttribute("data-motion")).toBe("off");
  });
});
