import { useEffect, useMemo, useState } from "react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  BarChart,
  Bar,
  Cell,
  CartesianGrid,
} from "recharts";
import {
  Trophy, Lock, Gamepad2, Crown, CheckCircle2, Percent, Flame, CalendarDays, Sparkles,
} from "lucide-react";
import { platformLabel } from "../../lib/platforms";
import { fmtDate } from "../../lib/format";
import { RARITY_TIER_HEX } from "../../lib/rarity";
import { Button, Surface } from "../../components/ui";
import { ACCENT_PRESETS, useSettings } from "../../store/settingsStore";
import { imgUrl, imgUrlFallback } from "../../lib/imgUrl";
import { api } from "../../api";
import type { ProgressionPoint, Stats } from "../../types";

const MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** All-time: cumulative running total, labeled YYYY-MM. A single year: per-month count, zero-filled Jan–Dec. */
function chartData(points: ProgressionPoint[], year: number | "all") {
  if (year === "all") {
    return points.map((p) => ({ label: p.month.slice(0, 7), value: p.total }));
  }
  const byMonth = new Map(points.filter((p) => p.month.startsWith(`${year}-`)).map((p) => [p.month.slice(5, 7), p.cnt]));
  return MONTH_LABELS.map((label, i) => ({
    label,
    value: byMonth.get(String(i + 1).padStart(2, "0")) ?? 0,
  }));
}

const CHART_TOOLTIP = { background: "#121826", border: "1px solid #232c42", borderRadius: 8 } as const;

// First slot is the brand accent (follows the Preferences preset); the rest
// are fixed categorical colors.
const platformBarColors = (accent: string) => [accent, "#3ecf8e", "#f0b429", "#e879f9", "#38bdf8", "#fb7185", "#a78bfa"];

function Tile({ icon, label, value }: { icon: React.ReactNode; label: string; value: string | number }) {
  return (
    <Surface className="p-4">
      <div className="flex items-center gap-2 text-faint">{icon}</div>
      <div className="mt-2 text-2xl font-bold tabular-nums text-slate-100">{value}</div>
      <div className="mt-0.5 text-xs uppercase tracking-wide text-faint">{label}</div>
    </Surface>
  );
}

function Record({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Surface className="p-4">
      <div className="text-xs uppercase tracking-wide text-faint">{label}</div>
      <div className="mt-1 text-lg font-semibold text-slate-100">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-muted">{sub}</div>}
    </Surface>
  );
}

/**
 * The page has three distinct states. Keeping them apart matters: a `null`
 * stats value used to double as "loading", so a failed request rendered the
 * loading text forever with no way to recover.
 */
type LoadState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ok"; stats: Stats };

export function StatisticsPage() {
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [year, setYear] = useState<number | "all">("all");
  // SVG chart colors need a real color, not a var — take it from the accent preset.
  const accentHex = ACCENT_PRESETS[useSettings((s) => s.accent)]?.accent ?? "#5b8cff";

  // api.* throws on a non-2xx response, so any backend failure lands in the
  // error state with the server's message instead of a permanent spinner.
  async function load() {
    setState({ status: "loading" });
    try {
      const stats = await api.statistics();
      setState({ status: "ok", stats });
    } catch (e) {
      setState({ status: "error", message: e instanceof Error ? e.message : String(e) });
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loaded = state.status === "ok" ? state.stats : null;
  const achievementsChart = useMemo(() => (loaded ? chartData(loaded.progression, year) : []), [loaded, year]);
  const pointsChart = useMemo(() => (loaded ? chartData(loaded.points_progression, year) : []), [loaded, year]);

  if (state.status === "loading") return <div className="py-16 text-center text-muted">Loading statistics…</div>;

  if (state.status === "error") {
    return (
      <Surface className="p-6 text-center">
        <div className="text-sm font-semibold text-slate-200">Could not load statistics</div>
        <p className="mt-1 break-words text-xs text-muted">{state.message}</p>
        <Button variant="ghost" className="mt-4" onClick={() => void load()}>
          Retry
        </Button>
      </Surface>
    );
  }

  const stats = state.stats;
  const g = stats.general;
  const num = (k: keyof typeof g) => Number(g[k] ?? 0);
  const platforms = stats.platforms
    .map((p) => ({ name: platformLabel(p.platform), earned: p.earned }))
    .sort((a, b) => b.earned - a.earned);
  const rarity = stats.rarity.map((r) => ({ ...r, color: RARITY_TIER_HEX[r.tier] ?? "#94a3b8" }));
  const totalRarity = rarity.reduce((a, r) => a + r.cnt, 0);

  return (
    <div className="space-y-6">
      {/* headline tiles */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
        <Tile icon={<Trophy size={15} />} label="Unlocked" value={num("unlocked").toLocaleString()} />
        <Tile icon={<Lock size={15} />} label="Locked" value={num("locked").toLocaleString()} />
        <Tile icon={<Gamepad2 size={15} />} label="Games" value={num("games_total").toLocaleString()} />
        <Tile icon={<Crown size={15} />} label="Mastered" value={num("mastered").toLocaleString()} />
        <Tile icon={<CheckCircle2 size={15} />} label="Finished 80%+" value={num("finished").toLocaleString()} />
        <Tile icon={<Percent size={15} />} label="Avg completion" value={`${g.avg_completion ?? 0}%`} />
        <Tile icon={<Percent size={15} />} label="Overall" value={`${g.absolute_completion ?? 0}%`} />
        <Tile icon={<Flame size={15} />} label="Best streak" value={`${num("best_streak_days")}d`} />
      </div>

      {/* records */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Record
          label="Best day"
          value={`${num("daily_max").toLocaleString()} achievements`}
          sub={fmtDate(g.best_day as string) ?? undefined}
        />
        <Record
          label="Best month"
          value={`${num("best_month_cnt").toLocaleString()} achievements`}
          sub={g.best_month ? String(g.best_month).slice(0, 7) : undefined}
        />
        <Record
          label="Backlog"
          value={`${num("active_games").toLocaleString()} active`}
          sub={`${num("untouched_games").toLocaleString()} untouched`}
        />
        <Record
          label="Longest streak"
          value={`${num("best_streak_days")} days`}
          sub={
            g.best_streak_start && g.best_streak_end
              ? `${fmtDate(g.best_streak_start as string)} – ${fmtDate(g.best_streak_end as string)}`
              : undefined
          }
        />
      </div>

      {/* on this day */}
      {stats.on_this_day.length > 0 && (
        <Surface className="p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
            <Sparkles size={15} className="text-faint" /> On this day
          </div>
          <div className="space-y-2">
            {stats.on_this_day.map((e, i) => (
              <div key={i} className="flex items-center gap-3 rounded-lg bg-ink-800 px-3 py-2">
                {e.icon_url ? (
                  <img src={imgUrl(e.icon_url)} onError={imgUrlFallback} alt="" className="h-8 w-8 shrink-0 rounded" />
                ) : (
                  <div className="h-8 w-8 shrink-0 rounded bg-ink-700" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium text-slate-100">{e.achievement_name}</div>
                  <div className="truncate text-xs text-muted">
                    {e.game_name} · {platformLabel(e.platform)}
                  </div>
                </div>
                <div className="shrink-0 text-xs text-faint">
                  {e.years_ago} {e.years_ago === 1 ? "year" : "years"} ago
                </div>
              </div>
            ))}
          </div>
        </Surface>
      )}

      {/* progression */}
      <Surface className="p-4">
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-200">
            <CalendarDays size={15} className="text-faint" /> Achievements over time
          </div>
          <select
            value={year}
            onChange={(e) => setYear(e.target.value === "all" ? "all" : Number(e.target.value))}
            className="rounded-lg border border-line bg-ink-800 px-2 py-1 text-xs text-slate-200"
          >
            <option value="all">All time</option>
            {stats.progression_years.map((y) => (
              <option key={y} value={y}>{y}</option>
            ))}
          </select>
        </div>
        <ResponsiveContainer width="100%" height={260}>
          <AreaChart data={achievementsChart}>
            <defs>
              <linearGradient id="grad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={accentHex} stopOpacity={0.5} />
                <stop offset="100%" stopColor={accentHex} stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#232c42" />
            <XAxis dataKey="label" stroke="#4d5a75" fontSize={11} />
            <YAxis stroke="#4d5a75" fontSize={11} allowDecimals={false} />
            <Tooltip contentStyle={CHART_TOOLTIP} />
            <Area type="monotone" dataKey="value" stroke={accentHex} fill="url(#grad)" strokeWidth={2} />
          </AreaChart>
        </ResponsiveContainer>
      </Surface>

      {/* points progression */}
      <Surface className="p-4">
        <div className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-200">
          <Trophy size={15} className="text-faint" /> Points {year === "all" ? "over time" : `earned in ${year}`}
        </div>
        <ResponsiveContainer width="100%" height={220}>
          <AreaChart data={pointsChart}>
            <defs>
              <linearGradient id="gradPts" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#f0b429" stopOpacity={0.5} />
                <stop offset="100%" stopColor="#f0b429" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#232c42" />
            <XAxis dataKey="label" stroke="#4d5a75" fontSize={11} />
            <YAxis stroke="#4d5a75" fontSize={11} allowDecimals={false} />
            <Tooltip contentStyle={CHART_TOOLTIP} />
            <Area type="monotone" dataKey="value" stroke="#f0b429" fill="url(#gradPts)" strokeWidth={2} />
          </AreaChart>
        </ResponsiveContainer>
      </Surface>

      {/* rarity + completion distribution */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Surface className="p-4">
          <div className="mb-4 text-sm font-semibold text-slate-200">Unlocked by rarity</div>
          {totalRarity === 0 ? (
            <div className="py-8 text-center text-sm text-muted">No rarity data yet.</div>
          ) : (
            <div className="space-y-3">
              {rarity.map((r) => (
                <div key={r.tier}>
                  <div className="mb-1 flex items-center justify-between text-xs">
                    <span style={{ color: r.color }} className="font-medium">{r.tier}</span>
                    <span className="tabular-nums text-muted">
                      {r.cnt.toLocaleString()} ({Math.round((r.cnt / totalRarity) * 100)}%)
                    </span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-ink-700">
                    <div
                      className="h-full rounded-full"
                      style={{ width: `${(r.cnt / totalRarity) * 100}%`, background: r.color }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </Surface>

        <Surface className="p-4">
          <div className="mb-4 text-sm font-semibold text-slate-200">Games by completion</div>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={stats.completion_dist}>
              <CartesianGrid strokeDasharray="3 3" stroke="#232c42" />
              <XAxis dataKey="bracket" stroke="#4d5a75" fontSize={11} />
              <YAxis stroke="#4d5a75" fontSize={11} allowDecimals={false} />
              <Tooltip cursor={{ fill: "#161d2e" }} contentStyle={CHART_TOOLTIP} />
              <Bar dataKey="cnt" fill={accentHex} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Surface>
      </div>

      {/* platform comparison */}
      <Surface className="p-4">
        <div className="mb-4 text-sm font-semibold text-slate-200">Achievements by platform</div>
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={platforms}>
            <CartesianGrid strokeDasharray="3 3" stroke="#232c42" />
            <XAxis dataKey="name" stroke="#4d5a75" fontSize={11} />
            <YAxis stroke="#4d5a75" fontSize={11} />
            <Tooltip cursor={{ fill: "#161d2e" }} contentStyle={CHART_TOOLTIP} />
            <Bar dataKey="earned" radius={[4, 4, 0, 0]}>
              {platforms.map((_, i) => (
                <Cell key={i} fill={platformBarColors(accentHex)[i % 7]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </Surface>
    </div>
  );
}
