// Checklist P1 -- worker-capacity-aware crew scheduling. Each wall side is
// its own physical work front with a real capacity limit (crew_scheduling.py
// on the backend); this panel lets you try a team size and see how it's
// actually distributed across fronts, instead of assuming "more workers"
// always divides evenly and always helps.
import { useState } from 'react'
import { apiErrorMessage, getCrewPlan } from '../api/client'

function fmt(n, digits = 1) {
  return n == null ? '—' : Number(n).toLocaleString(undefined, { maximumFractionDigits: digits })
}

export default function CrewPlanPanel({ projectId, takeoffParams }) {
  const [teamSize, setTeamSize] = useState(10)
  const [plan, setPlan] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const submit = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await getCrewPlan(projectId, { team_size: Number(teamSize), ...takeoffParams })
      setPlan(data)
    } catch (err) {
      setError(apiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-4 text-sm text-slate-200 shadow-xl">
      <div className="font-semibold mb-1 text-slate-100">Crew Allocation Plan</div>
      <p className="text-xs text-slate-400 mb-3">
        Each wall side is its own work front with a real capacity limit — see where a bigger crew actually helps,
        and where the extra hands go to waste.
      </p>

      <div className="flex gap-2 mb-3">
        <label className="flex-1 flex flex-col gap-0.5">
          <span className="text-xs text-slate-400">Team size (masons)</span>
          <input
            type="number"
            min="0"
            value={teamSize}
            onChange={(e) => setTeamSize(e.target.value)}
            className="rounded-md bg-slate-800 border border-slate-600 px-2 py-1 text-sm text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
          />
        </label>
        <button
          onClick={submit}
          disabled={loading}
          className="self-end px-3 py-1.5 rounded-md bg-sky-600 hover:bg-sky-500 disabled:opacity-50 disabled:cursor-not-allowed transition font-medium text-sm"
        >
          {loading ? 'Planning…' : 'Plan Crew'}
        </button>
      </div>

      {error && <div className="mt-2 text-xs text-red-400">{error}</div>}

      {plan && (
        <div className="mt-1 flex flex-col gap-3 text-xs">
          {plan.wasted_workers > 0 && (
            <div className="rounded-md border border-amber-600/40 bg-amber-500/10 px-2 py-1.5 text-amber-300">
              <span className="font-semibold">{plan.wasted_workers} worker{plan.wasted_workers === 1 ? '' : 's'}</span>{' '}
              can't be usefully placed on any wall front right now — every front is already at its own capacity
              limit. Adding them won't finish the wall stage any faster.
            </div>
          )}

          <table className="w-full text-left">
            <thead>
              <tr className="text-sky-400">
                <th className="font-normal pb-1">Side</th>
                <th className="font-normal pb-1 text-right whitespace-nowrap">Max</th>
                <th className="font-normal pb-1 text-right whitespace-nowrap">Crew</th>
                <th className="font-normal pb-1 text-right">Days</th>
              </tr>
            </thead>
            <tbody>
              {plan.sides.map((s) => (
                <tr key={s.side} className="border-t border-slate-800">
                  <td className="py-1 text-slate-200">{s.side}</td>
                  <td className="py-1 text-right text-slate-400">{s.max_crew}</td>
                  <td className="py-1 text-right text-slate-200">
                    {s.assigned_crew}
                    {s.assigned_crew === 0 && <span className="text-slate-500"> (waits)</span>}
                  </td>
                  <td className="py-1 text-right text-slate-200">{s.working_days == null ? '—' : fmt(s.working_days)}</td>
                </tr>
              ))}
              <tr className="border-t border-slate-600 font-semibold">
                <td className="py-1 text-slate-100">Overall (slowest front)</td>
                <td className="py-1" colSpan={2}></td>
                <td className="py-1 text-right text-slate-100">{fmt(plan.overall_working_days)} days</td>
              </tr>
            </tbody>
          </table>

          <p className="text-slate-500">
            "Max crew" assumes {plan.linear_ft_per_mason} linear ft of unobstructed wall face per mason before
            they start crowding each other — a rule-of-thumb site-layout assumption, not measured from this
            project.
          </p>
        </div>
      )}
    </div>
  )
}
