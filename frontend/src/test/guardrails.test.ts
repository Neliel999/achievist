import { describe, expect, it } from "vitest";
import * as ts from "typescript";

/**
 * Source-scan guard rails for the UI refactor (issue #103) — the frontend
 * counterpart of the backend's route inventory test: conventions that had no
 * net until now become enforced checks. They run inside the `npm test` step
 * the frontend CI job already executes, so no new CI wiring and no ESLint
 * dependency are needed.
 *
 * Each src module is parsed with the TypeScript compiler (already a
 * devDependency), so comments and JSX text are never mistaken for code.
 *
 * Rules:
 *  1. No `fetch` call outside the API layer (src/api.ts and src/api/*) — the
 *     API layer owns the global so every request goes through its error
 *     handling.
 *  2. No role="button" on a non-button JSX element: a button role flattens the
 *     subtree into one opaque accessible name and can nest invalidly.
 *  3. No hex or `rgba(` literals in string literals of any .tsx under src/ —
 *     WARN-ONLY until phase 4 (draft 29) moves the chart palette into the
 *     allowlisted chartTheme module; until then the known legacy literals
 *     are reported, not failed. Test files (*.test.tsx) are exempt: their
 *     fixtures legitimately use literal colors, and keeping them out makes
 *     the phase-4 flip a pure assertion change.
 *
 * Known limitations (documented, not enforced): rule 1 tracks direct call
 * sites only — an aliased or renamed reference (`const f = window.fetch`)
 * is not followed. Rule 3 covers .tsx only; the .ts palettes (lib/rarity.ts,
 * store/settingsStore.ts) are phase-4 chartTheme material, out of scope here.
 */

// Raw source of every module under src/, keyed by path relative to this file
// ("../components/ui.tsx"). `?raw` keeps them as strings, so the scan needs no
// node:fs and typechecks without @types/node.
const sources = import.meta.glob("../**/*.{ts,tsx}", {
  eager: true,
  query: "?raw",
  import: "default",
}) as Record<string, string>;

const SELF = "../test/guardrails.test.ts";
const API_LAYER = "../api.ts";
/** The API layer owns fetch: the barrel plus everything under src/api/. */
const isApiLayer = (file: string) => file === API_LAYER || file.startsWith("../api/");
/** chartTheme (phase 4, draft 29) is the one place raw color literals may live. */
const COLOR_LITERAL_ALLOWLIST = [/chartTheme\.[jt]sx?$/];

function parse(file: string, text: string): ts.SourceFile {
  return ts.createSourceFile(
    file,
    text,
    ts.ScriptTarget.Latest,
    /* setParentNodes */ true,
    file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
}

function lineOf(sf: ts.SourceFile, node: ts.Node): number {
  return sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
}

function walk(node: ts.Node, visit: (n: ts.Node) => void): void {
  visit(node);
  node.forEachChild((child) => walk(child, visit));
}

/** Every call whose callee is `fetch` or `….fetch` (e.g. window.fetch). */
function fetchCallSites(sf: ts.SourceFile): { line: number; callee: string }[] {
  const hits: { line: number; callee: string }[] = [];
  walk(sf, (n) => {
    if (!ts.isCallExpression(n)) return;
    const e = n.expression;
    if ((ts.isIdentifier(e) && e.text === "fetch") || (ts.isPropertyAccessExpression(e) && e.name.text === "fetch")) {
      hits.push({ line: lineOf(sf, n), callee: e.getText(sf) });
    }
  });
  return hits;
}

/** JSX elements carrying role="button" on a tag other than <button>. */
function roleButtonSites(sf: ts.SourceFile): { line: number; tag: string }[] {
  const hits: { line: number; tag: string }[] = [];
  const attrValue = (attr: ts.JsxAttribute): string | undefined => {
    const init = attr.initializer;
    if (init && (ts.isStringLiteral(init) || ts.isNoSubstitutionTemplateLiteral(init))) return init.text;
    if (
      init &&
      ts.isJsxExpression(init) &&
      init.expression &&
      (ts.isStringLiteral(init.expression) || ts.isNoSubstitutionTemplateLiteral(init.expression))
    ) {
      return init.expression.text;
    }
    return undefined;
  };
  walk(sf, (n) => {
    if (!ts.isJsxOpeningElement(n) && !ts.isJsxSelfClosingElement(n)) return;
    const role = n.attributes.properties.find(
      (p): p is ts.JsxAttribute => ts.isJsxAttribute(p) && ts.isIdentifier(p.name) && p.name.text === "role",
    );
    if (!role || attrValue(role) !== "button") return;
    const tag = n.tagName.getText(sf);
    if (tag.toLowerCase() === "button") return;
    // a wrapper rendered as a button (e.g. <Surface as="button">) is fine
    const as = n.attributes.properties.find(
      (p): p is ts.JsxAttribute => ts.isJsxAttribute(p) && ts.isIdentifier(p.name) && p.name.text === "as",
    );
    if (as && attrValue(as) === "button") return;
    hits.push({ line: lineOf(sf, n), tag });
  });
  return hits;
}

/** String/template literals containing a hex color or an rgb()/rgba( call. */
function colorLiterals(sf: ts.SourceFile): { line: number; text: string }[] {
  const hits: { line: number; text: string }[] = [];
  const scan = (node: ts.Node, text: string) => {
    if (/#(?:[0-9a-fA-F]{3,8})\b|rgba?\(/i.test(text)) {
      hits.push({ line: lineOf(sf, node), text: node.getText(sf) });
    }
  };
  walk(sf, (n) => {
    if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) scan(n, n.text);
    else if (ts.isTemplateExpression(n)) {
      scan(n, n.head.text + n.templateSpans.map((s) => s.literal.text).join(""));
    }
  });
  return hits;
}

describe("guard rails: scan inputs", () => {
  it("loads the src tree for scanning (canary against a silent empty glob)", () => {
    const files = Object.keys(sources);
    expect(files.length).toBeGreaterThan(50);
    expect(files).toContain(API_LAYER);
    expect(files).toContain("../api/client.ts");
  });
});

describe("guard rail: fetch is confined to the API layer (src/api/)", () => {
  it("finds no fetch call outside src/api.ts and src/api/*", () => {
    const offenders: string[] = [];
    for (const [file, raw] of Object.entries(sources)) {
      if (file === SELF || isApiLayer(file)) continue;
      for (const hit of fetchCallSites(parse(file, raw))) {
        offenders.push(`${file}:${hit.line} ${hit.callee}(…)`);
      }
    }
    expect(offenders, offenders.join("\n")).toEqual([]);
  });
});

describe('guard rail: no role="button" on non-button elements', () => {
  it('only allows role="button" on a <button> tag', () => {
    const offenders: string[] = [];
    for (const [file, raw] of Object.entries(sources)) {
      if (file === SELF || !file.endsWith(".tsx")) continue;
      for (const hit of roleButtonSites(parse(file, raw))) {
        offenders.push(`${file}:${hit.line} <${hit.tag} … role="button">`);
      }
    }
    expect(offenders, offenders.join("\n")).toEqual([]);
  });
});

describe("guard rail: no raw color literals in tsx (warn-only until phase 4)", () => {
  it("warns on hex/rgba( string literals outside the chartTheme allowlist", () => {
    const warnings: string[] = [];
    for (const [file, raw] of Object.entries(sources)) {
      // test fixtures may use literal colors; the convention targets shipped
      // components, and exempting tests keeps the phase-4 flip a pure
      // assertion change
      if (file === SELF || !file.endsWith(".tsx") || /\.test\.tsx$/.test(file)) continue;
      if (COLOR_LITERAL_ALLOWLIST.some((re) => re.test(file))) continue;
      for (const hit of colorLiterals(parse(file, raw))) {
        warnings.push(`${file}:${hit.line} ${hit.text}`);
      }
    }
    if (warnings.length > 0) {
      console.warn(
        `[guardrails] ${warnings.length} raw color literal(s) in tsx sources — warn-only until phase 4 (draft 29) moves the palette into chartTheme:\n` +
          warnings.map((w) => `  ${w}`).join("\n"),
      );
    }
    // Warn-only by design (issue #103): legacy literals must not fail CI
    // before phase 4 lands; the rule flips to an error there.
    expect(warnings).toBeInstanceOf(Array);
  });
});
