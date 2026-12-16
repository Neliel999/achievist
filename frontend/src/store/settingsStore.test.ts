import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { ACCENT_PRESETS, applyAccent, applyMotion, useSettings } from "./settingsStore";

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

const ACCENT_VARS = ["--color-accent", "--color-accent-soft", "--color-accent-violet"];

describe("applyAccent", () => {
  beforeEach(() => {
    const style = document.documentElement.style;
    for (const prop of Array.from(style)) style.removeProperty(prop);
  });

  it("sets exactly the three accent variables for the preset", () => {
    applyAccent("emerald");
    const style = document.documentElement.style;
    expect(style.getPropertyValue("--color-accent")).toBe(ACCENT_PRESETS.emerald.accent);
    expect(style.getPropertyValue("--color-accent-violet")).toBe(ACCENT_PRESETS.emerald.violet);
    expect(style.getPropertyValue("--color-accent-soft")).toBe(ACCENT_PRESETS.emerald.soft);
    const customProps = Array.from(style)
      .filter((prop) => prop.startsWith("--"))
      .sort();
    expect(customProps).toEqual([...ACCENT_VARS].sort());
  });

  it("leaves --shadow-glow alone — @theme derives it from --color-accent", () => {
    const style = document.documentElement.style;
    style.setProperty("--shadow-glow", "sentinel");
    applyAccent("rose");
    expect(style.getPropertyValue("--shadow-glow")).toBe("sentinel");
  });

  it("falls back to the azure preset for an unknown key", () => {
    applyAccent("not-a-preset");
    expect(document.documentElement.style.getPropertyValue("--color-accent")).toBe(
      ACCENT_PRESETS.azure.accent,
    );
  });
});
