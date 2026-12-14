import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ProgressBar } from "../../../components/ui";
import { fmtPlaytime } from "../../../lib/format";
import { platformLabel } from "../../../lib/platforms";
import type { PlatformChart } from "../../../types";
import type { WidgetContext } from "./types";

/** One color per platform, wrapping around if there are more than this. */
const PALETTE = ["#5b8cff", "#8b5cf6", "#22d3ee", "#34d399", "#fbbf24", "#f472b6", "#a3e635", "#fb923c"];

/**
 * Per-platform completion. The default "list" view is rows with progress
 * bars (ordered by game count, which is what the summary sorts on); the
 * chart setting swaps that for a pie, donut or bar graph — all drawn with
 * recharts, which the app already depends on for the Statistics page, so no
 * new dependency. Every view keeps the click-through to that platform's games.
 *
 * The playtime column only appears in list view when at least one platform
 * reports it: Steam and PSN do, Xbox does not, and a column of em-dashes is
 * noise.
 */
export function PlatformBreakdownWidget({
  byPlatform,
  chart = "list",
  navigate,
}: WidgetContext & { chart?: PlatformChart }) {
  const showPlaytime = byPlatform.some((p) => (p.total_playtime_minutes ?? 0) > 0);
  const gamesPage = (platform: string) => navigate(`/games?platform=${encodeURIComponent(platform)}`);

  if (chart !== "list") {
    const data = byPlatform.map((p) => ({
      name: platformLabel(p.platform),
      pct: Math.round(p.pct),
      games: p.games,
      platform: p.platform,
    }));
    // Pie/donut get the legend beside the chart (a row); the bar graph is
    // wide enough that its legend stays underneath.
    const sideLegend = chart === "pie" || chart === "donut";
    const legend = (
      <ul className={`flex ${sideLegend ? "flex-col justify-center gap-1.5" : "mt-2 flex-wrap gap-x-3 gap-y-1"}`}>
        {data.map((d, i) => (
          <li key={d.platform}>
            <button
              type="button"
              onClick={() => gamesPage(d.platform)}
              className="flex items-center gap-1.5 text-[11px] text-muted transition hover:text-slate-200"
            >
              <span
                aria-hidden="true"
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ background: PALETTE[i % PALETTE.length] }}
              />
              {d.name} <span className="tabular-nums text-faint">{d.pct}%</span>
            </button>
          </li>
        ))}
      </ul>
    );
    return (
      <div className={sideLegend ? "flex items-center gap-4" : ""}>
        <div
          role="img"
          aria-label={`Platform breakdown ${chart} chart: ${data
            .map((d) => `${d.name} ${d.pct}%`)
            .join(", ")}`}
          className={`h-52 ${sideLegend ? "min-w-0 flex-1" : "w-full"}`}
        >
          <ResponsiveContainer width="100%" height="100%">
            {chart === "bar" ? (
              <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
                <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#8b93a7" }} tickLine={false} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: "#8b93a7" }} tickLine={false} />
                <Tooltip
                  cursor={{ fill: "rgba(255,255,255,0.04)" }}
                  contentStyle={{ background: "#141824", border: "1px solid #2a3040", borderRadius: 8, fontSize: 12 }}
                  formatter={(value: number, _name, entry) => [
                    `${value}% · ${entry.payload.games} ${entry.payload.games === 1 ? "game" : "games"}`,
                    entry.payload.name,
                  ]}
                />
                <Bar dataKey="pct" radius={[4, 4, 0, 0]} onClick={(d) => gamesPage(d.platform)}>
                  {data.map((d, i) => (
                    <Cell key={d.platform} fill={PALETTE[i % PALETTE.length]} style={{ cursor: "pointer" }} />
                  ))}
                </Bar>
              </BarChart>
            ) : (
              <PieChart>
                <Pie
                  data={data}
                  dataKey="pct"
                  nameKey="name"
                  innerRadius={chart === "donut" ? 48 : 0}
                  outerRadius={76}
                  paddingAngle={2}
                  strokeWidth={0}
                  onClick={(d) => gamesPage(d.platform)}
                >
                  {data.map((d, i) => (
                    <Cell key={d.platform} fill={PALETTE[i % PALETTE.length]} style={{ cursor: "pointer" }} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ background: "#141824", border: "1px solid #2a3040", borderRadius: 8, fontSize: 12 }}
                  formatter={(value: number, name, entry) => [
                    `${value}% · ${entry.payload.games} ${entry.payload.games === 1 ? "game" : "games"}`,
                    name,
                  ]}
                />
              </PieChart>
            )}
          </ResponsiveContainer>
        </div>
        {/* HTML legend rather than the chart's, so each entry is a real button
            that keeps the click-through in every input modality. */}
        {legend}
      </div>
    );
  }

  return (
    <ul className="space-y-2">
      {byPlatform.map((p) => {
        const played = fmtPlaytime(p.total_playtime_minutes);
        return (
          <li key={p.platform}>
            <button
              onClick={() => gamesPage(p.platform)}
              aria-label={`Show ${platformLabel(p.platform)} games`}
              className="w-full rounded-lg bg-ink-800 px-3 py-2 text-left transition hover:bg-ink-700"
            >
              <div className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 truncate text-sm font-medium text-slate-100">
                  {platformLabel(p.platform)}
                  <span className="ml-2 text-[11px] font-normal text-faint">
                    {p.games} {p.games === 1 ? "game" : "games"}
                  </span>
                </span>
                <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-200">
                  {Math.round(p.pct)}%
                </span>
              </div>
              <ProgressBar pct={p.pct} className="mt-1.5 h-1.5" />
              <div className="mt-1 flex justify-between gap-2 text-[11px] text-faint">
                <span className="tabular-nums">
                  {p.earned.toLocaleString()} / {p.possible.toLocaleString()} achievements
                </span>
                {showPlaytime && played && <span>{played}</span>}
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
