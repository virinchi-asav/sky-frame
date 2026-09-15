// Section 6.4 -- Answer Popup (animated card).
// Slide/fade transition, appears directly under the LLM module, same panel
// width. Displays completion date, material needed, narrative summary.
export default function AnswerPopup({ result }) {
  if (!result) return null

  const { completion_date, material_needed, narrative_summary } = result

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-sky-700/50 p-4 text-sm text-slate-200 shadow-xl animate-[fadeslide_0.3s_ease-out]">
      <div className="font-semibold mb-2 text-sky-300">Prediction</div>

      <div className="mb-2">
        <span className="text-xs text-slate-400 block">Estimated completion</span>
        <span className="text-lg font-semibold text-slate-100">{completion_date}</span>
      </div>

      {material_needed && (
        <div className="mb-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
          {Object.entries(material_needed).map(([key, value]) => (
            <div key={key} className="flex justify-between border-b border-slate-800 pb-0.5">
              <span className="text-slate-400">{key.replaceAll('_', ' ')}</span>
              <span className="text-slate-100 font-medium">{typeof value === 'number' ? value.toLocaleString() : value}</span>
            </div>
          ))}
        </div>
      )}

      {narrative_summary && (
        <p className="text-xs text-slate-300 leading-relaxed mt-2">{narrative_summary}</p>
      )}
    </div>
  )
}
