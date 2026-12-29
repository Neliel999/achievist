import { BackupsSection } from "./BackupsSection";
import { CoversSection } from "./CoversSection";
import { DiagnosticsSection } from "./DiagnosticsSection";
import { FamilySection } from "./FamilySection";
import { HltbSection } from "./HltbSection";
import { useBackupsSection } from "./useBackupsSection";
import { useCoversSection } from "./useCoversSection";
import { useDiagnosticsSection } from "./useDiagnosticsSection";
import { useFamilySection } from "./useFamilySection";
import { useHltbSection } from "./useHltbSection";

/**
 * Every section here acts on the whole install, not on one person: the cover
 * and time-to-beat jobs rewrite rows in everyone's library, and the cover one
 * says so — it overwrites manually chosen art. So the page is admin-only, and
 * Nav hides the tab for everyone else. Personal export moved to the profile
 * modal, where it belongs. Keep it that way: anything user-scoped that lands
 * here becomes invisible to the people it is for.
 */
export function MaintenancePage() {
  const family = useFamilySection();
  const covers = useCoversSection();
  const hltb = useHltbSection();
  const backups = useBackupsSection();
  const diagnostics = useDiagnosticsSection();

  return (
    <div>
      <div className="mb-2 text-lg font-semibold text-slate-100">Maintenance</div>
      <p className="mb-5 text-sm text-muted">
        App-wide background jobs: database backups and enrichment (cover art, time-to-beat). These
        affect every account in this install.
      </p>

      <FamilySection {...family} />
      <CoversSection {...covers} />
      <HltbSection {...hltb} />
      <BackupsSection {...backups} />
      <DiagnosticsSection {...diagnostics} />
    </div>
  );
}
