import { api } from "../../../api";
import { useDashboardLayout } from "../dashboard/useDashboardLayout";
import { DEFAULT_HOME_LAYOUT, WIDGETS } from "./registry";
import type { HomeLayout } from "../../../types";
import type { WidgetId } from "./types";

// Module-level so the hook's load/save effects don't re-fire on every render
// (an inline arrow would be a new function identity each time and loop).
const loadHomeLayout = (): Promise<HomeLayout | null | undefined> =>
  api.profile().then((p) => p?.home_layout);
const saveHomeLayout = (layout: HomeLayout): Promise<HomeLayout | null | undefined> =>
  api.updateHomeLayout(layout).then((p) => p?.home_layout);

/**
 * Home's dashboard layout, bound to the profile's home_layout column: the
 * generic useDashboardLayout machinery with Home's catalog and the profile
 * endpoints injected.
 */
export function useHomeLayout() {
  return useDashboardLayout<WidgetId>({
    widgets: WIDGETS,
    defaultLayout: DEFAULT_HOME_LAYOUT,
    load: loadHomeLayout,
    save: saveHomeLayout,
  });
}
