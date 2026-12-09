import type { ReactNode } from "react";
import type { WidgetPrefs } from "../../../types";

/**
 * The shapes a dashboard page's widget catalog is built from — the generic
 * half of the contract. A page declares its widgets as data
 * (`WidgetDefinition[]`) plus a context object it fetches once; the Dashboard
 * component in this module renders any catalog on the drag grid, so making
 * another page customizable is declaring widgets, not copying grid code.
 *
 * Ids are a contract with the server: app/main.py's HOME_WIDGET_IDS is the
 * allowlist a saved layout is validated against, so an id added here must
 * exist there too, and vice versa.
 */

export type SettingValue = number | string;

/** A per-widget setting control shown in customize mode. */
export type WidgetSettingSpec =
  | {
      key: string;
      label: string;
      min: number;
      max: number;
      default: number;
      hint?: string;
      kind: "number";
    }
  | {
      key: string;
      label: string;
      options: { value: string; label: string }[];
      default: string;
      kind: "select";
    };

/** The gradient chip tones a widget's icon can wear (see WidgetIcon). */
export type WidgetTone = "accent" | "violet" | "rose" | "cyan" | "amber" | "green";

export interface WidgetDefinition<ID extends string, Ctx> {
  id: ID;
  /** Shown in the card's title bar and in the picker. */
  title: string;
  /** One line under the title in the picker — what the panel is for. */
  description: string;
  icon: ReactNode;
  /** Gradient chip tone for the icon, in the title bar and the picker. */
  tone?: WidgetTone;
  /**
   * Whether a brand-new dashboard (or one that has never mentioned this
   * widget) includes it.
   */
  defaultVisible: boolean;
  /**
   * The panel's body, or null when there's nothing to show.
   *
   * The emptiness check has to happen here rather than inside the body
   * component: the dashboard decides whether to draw the card and its title
   * bar *before* mounting the body, so a component that returned null on its
   * own would leave an empty frame behind. In customize mode the frame is
   * kept anyway, and `emptyHint` fills it so the panel can still be moved or
   * removed.
   */
  render: (ctx: Ctx, prefs: WidgetPrefs) => ReactNode;
  /** Shown instead of the body when there is nothing to draw (customize mode). */
  emptyHint: string;
  /** Per-widget settings editable in customize mode (sizes live on the shell). */
  settings?: WidgetSettingSpec[];
  /**
   * Some panels bring their own card chrome. Those render without the
   * shell's frame.
   */
  framed?: boolean;
}
