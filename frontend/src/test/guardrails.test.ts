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
 *  1. No `fetch` call outside src/api/client.ts — the transport module owns
 *     the global, so every request goes through its ApiError/401 handling.
 *  2. No role="button" on a non-button JSX element: a button role flattens the
 *     subtree into one opaque accessible name and can nest invalidly.
 *  3. No hex or `rgba(` literals in string literals of any .tsx under src/ —
 *     WARN-ONLY until phase 4 (draft 29) moves the chart palette into the
 *     allowlisted chartTheme module; until then the known legacy literals
 *     are reported, not failed. Test files (*.test.tsx) are exempt: their
 *     fixtures legitimately use literal colors, and keeping them out makes
 *     the phase-4 flip a pure assertion change.
 *  4. No direct `api` client imports or `api.` calls in features/**\/*Page.tsx:
 *     page views read server state through hooks, never the transport client.
 *     Importing `ApiError` or API types from the barrel stays allowed.
 *  5. No `fetch` calls inside a `useEffect` callback in features/**\/*Page.tsx:
 *     server state belongs in the TanStack Query hooks, not page effects.
 *
 * Known limitations (documented, not enforced): rules 1 and 5 track direct
 * call sites only — an aliased or renamed reference (`const f = window.fetch`)
 * is not followed, and rule 5 only scans a useEffect callback written inline;
 * a fetch moved into a named function passed to the effect escapes the scan.
 * Rule 3 covers .tsx only; the .ts palettes (lib/rarity.ts,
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
/** The one module allowed to call fetch: the API transport layer. */
const API_LAYER = "../api/client.ts";
const isApiLayer = (file: string) => file === API_LAYER;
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

/** Every call under `root` whose callee is `fetch` or `….fetch` (e.g. window.fetch). */
function fetchCallSites(root: ts.Node, sf: ts.SourceFile): { line: number; callee: string }[] {
  const hits: { line: number; callee: string }[] = [];
  walk(root, (n) => {
    if (!ts.isCallExpression(n)) return;
    const e = n.expression;
    if ((ts.isIdentifier(e) && e.text === "fetch") || (ts.isPropertyAccessExpression(e) && e.name.text === "fetch")) {
      hits.push({ line: lineOf(sf, n), callee: e.getText(sf) });
    }
  });
  return hits;
}

/** fetch calls inside the callback passed to `useEffect(...)` / `React.useEffect(...)`. */
function useEffectFetchSites(sf: ts.SourceFile): { line: number; callee: string }[] {
  const hits: { line: number; callee: string }[] = [];
  walk(sf, (n) => {
    if (!ts.isCallExpression(n)) return;
    const callee = n.expression;
    const isUseEffect =
      (ts.isIdentifier(callee) && callee.text === "useEffect") ||
      (ts.isPropertyAccessExpression(callee) && callee.name.text === "useEffect");
    if (!isUseEffect) return;
    const callback = n.arguments[0];
    if (!callback) return;
    hits.push(...fetchCallSites(callback, sf));
  });
  return hits;
}

/** Feature page views: features/**\/*Page.tsx (test files end in .test.tsx). */
function isFeaturePage(file: string): boolean {
  return /^\.\.\/features\/.+Page\.tsx$/.test(file);
}

/** The barrel or implementation module of the API layer. */
const API_MODULE = /(?:^|\/)api(?:\/index)?(?:\.ts|\.tsx)?$/;

/** Imports of the `api` client, or direct `api.<prop>` accesses. */
function directApiSites(sf: ts.SourceFile): { line: number; detail: string }[] {
  const hits: { line: number; detail: string }[] = [];
  walk(sf, (n) => {
    if (ts.isImportDeclaration(n) && ts.isStringLiteral(n.moduleSpecifier)) {
      const spec = n.moduleSpecifier.text;
      if (!API_MODULE.test(spec)) return;
      const bindings = n.importClause?.namedBindings;
      if (bindings && ts.isNamespaceImport(bindings)) {
        hits.push({ line: lineOf(sf, n), detail: `import * as ${bindings.name.text} from "${spec}"` });
      } else if (bindings && ts.isNamedImports(bindings)) {
        for (const element of bindings.elements) {
          const imported = (element.propertyName ?? element.name).text;
          if (imported === "api") {
            hits.push({ line: lineOf(sf, element), detail: `import { api } from "${spec}"` });
          }
        }
      }
      return;
    }
    if (
      ts.isPropertyAccessExpression(n) &&
      ts.isIdentifier(n.expression) &&
      n.expression.text === "api"
    ) {
      hits.push({ line: lineOf(sf, n), detail: `api.${n.name.text}` });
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
    expect(files).toContain("../api.ts");
  });
});

describe("guard rail: fetch is confined to src/api/client.ts", () => {
  it("finds no fetch call outside the API transport module", () => {
    const offenders: string[] = [];
    for (const [file, raw] of Object.entries(sources)) {
      if (file === SELF || isApiLayer(file)) continue;
      const sf = parse(file, raw);
      for (const hit of fetchCallSites(sf, sf)) {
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

describe("guard rail: no direct api client in feature pages", () => {
  it("routes Page views through hooks instead of importing or calling api", () => {
    const offenders: string[] = [];
    for (const [file, raw] of Object.entries(sources)) {
      if (file === SELF || !isFeaturePage(file)) continue;
      for (const hit of directApiSites(parse(file, raw))) {
        offenders.push(`${file}:${hit.line} ${hit.detail}`);
      }
    }
    expect(offenders, offenders.join("\n")).toEqual([]);
  });
});

describe("guard rail: no fetch inside useEffect in feature pages", () => {
  it("keeps page effects free of ad-hoc fetches", () => {
    const offenders: string[] = [];
    for (const [file, raw] of Object.entries(sources)) {
      if (file === SELF || !isFeaturePage(file)) continue;
      for (const hit of useEffectFetchSites(parse(file, raw))) {
        offenders.push(`${file}:${hit.line} ${hit.callee}(…) in useEffect`);
      }
    }
    expect(offenders, offenders.join("\n")).toEqual([]);
  });
});

describe("guard rail detector controls", () => {
  it("flags direct api imports and calls but allows ApiError", () => {
    const bad = 'import { api } from "../../api";\nexport function X() { return api.games({}); }';
    expect(directApiSites(parse("../features/x/BadPage.tsx", bad))).toHaveLength(2);
    const ok = 'import { ApiError } from "../../api";\nexport const e = new ApiError(1, "x");';
    expect(directApiSites(parse("../features/x/OkPage.tsx", ok))).toEqual([]);
  });

  it("flags fetch inside useEffect and ignores fetch outside effects", () => {
    const bad =
      'import { useEffect } from "react";\nexport function X() { useEffect(() => { void fetch("/api/x"); }, []); return null; }';
    expect(useEffectFetchSites(parse("../features/x/BadPage.tsx", bad))).toHaveLength(1);
    const ok = 'export function load() { return fetch("/api/x"); }';
    expect(useEffectFetchSites(parse("../features/x/OkPage.tsx", ok))).toEqual([]);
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
