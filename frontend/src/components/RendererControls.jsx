// Section 6.2 -- Renderer Control Module (panel, top).
// Orbit play/pause/reverse, speed slider, camera presets, per-layer
// visibility toggles, video export. Drives ThreeRenderer purely through its
// imperative ref -- this component owns no three.js state itself.
//
// Layers are by element TYPE ("wall" brickwork vs. "cladding" steel-frame),
// not by floor -- the shed-envelope scope (BUILD.md's pivot) has no floors,
// just the one building envelope, so a floor toggle would always show a
// single meaningless "Floor null" entry. Toggling wall vs. cladding is the
// real distinction this scope has to offer.
import { useEffect, useState } from 'react'

const LAYER_LABELS = {
  wall: 'Brick Walls',
  cladding: 'Wall-Top Gap (needs cladding)',
  gable_infill: 'Gable Gap (needs cladding)',
  roof: 'Roof',
  footing: 'Footings',
  column: 'Concrete Pedestals',
  steel_column: 'Steel Frame Columns',
}

export default function RendererControls({ rendererRef, layerTypes }) {
  const [playing, setPlaying] = useState(false)
  const [direction, setDirection] = useState(1)
  const [speed, setSpeed] = useState(2)
  const [layerVisible, setLayerVisibleState] = useState({})
  const [exporting, setExporting] = useState(false)

  useEffect(() => {
    // default every layer to visible once we learn what layers exist
    setLayerVisibleState((prev) => {
      const next = { ...prev }
      for (const t of layerTypes) if (!(t in next)) next[t] = true
      return next
    })
  }, [layerTypes])

  const applyAutoRotate = (isPlaying, dir, spd) => {
    rendererRef.current?.setAutoRotate(isPlaying)
    rendererRef.current?.setAutoRotateSpeed(dir * spd)
  }

  const togglePlay = () => {
    const next = !playing
    setPlaying(next)
    applyAutoRotate(next, direction, speed)
  }

  const reverse = () => {
    const next = -direction
    setDirection(next)
    applyAutoRotate(playing, next, speed)
  }

  const handleSpeed = (e) => {
    const v = Number(e.target.value)
    setSpeed(v)
    applyAutoRotate(playing, direction, v)
  }

  const toggleLayer = (layerType) => {
    const next = !layerVisible[layerType]
    setLayerVisibleState((prev) => ({ ...prev, [layerType]: next }))
    rendererRef.current?.setLayerVisible(layerType, next)
  }

  const toggleExport = () => {
    if (exporting) {
      rendererRef.current?.stopExport()
      setExporting(false)
    } else {
      rendererRef.current?.startExport()
      setExporting(true)
    }
  }

  return (
    <div className="rounded-xl bg-[#0f1b2e]/90 backdrop-blur border border-slate-700 p-4 text-sm text-slate-200 shadow-xl">
      <div className="font-semibold mb-3 text-slate-100">Renderer</div>

      <div className="flex items-center gap-2 mb-3">
        <button
          onClick={togglePlay}
          className="px-3 py-1.5 rounded-md bg-slate-700 hover:bg-slate-600 transition"
        >
          {playing ? '⏸ Pause' : '▶ Orbit'}
        </button>
        <button
          onClick={reverse}
          className="px-3 py-1.5 rounded-md bg-slate-700 hover:bg-slate-600 transition"
          title="Reverse orbit direction"
        >
          ⟲ Reverse
        </button>
      </div>

      <label className="block mb-3">
        <span className="text-xs text-slate-400">Speed</span>
        <input
          type="range"
          min="0.5"
          max="8"
          step="0.5"
          value={speed}
          onChange={handleSpeed}
          className="w-full accent-sky-500"
        />
      </label>

      <div className="mb-3">
        <span className="text-xs text-slate-400 block mb-1">Camera</span>
        <div className="flex gap-2">
          {['iso', 'top', 'front', 'side'].map((preset) => (
            <button
              key={preset}
              onClick={() => rendererRef.current?.setCameraPreset(preset)}
              className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-600 text-xs capitalize"
            >
              {preset}
            </button>
          ))}
        </div>
      </div>

      {layerTypes.length > 0 && (
        <div className="mb-3">
          <span className="text-xs text-slate-400 block mb-1">Layers</span>
          <div className="flex flex-col gap-1">
            {layerTypes.map((t) => (
              <label key={t} className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={layerVisible[t] ?? true}
                  onChange={() => toggleLayer(t)}
                  className="accent-sky-500"
                />
                {LAYER_LABELS[t] ?? t}
              </label>
            ))}
          </div>
        </div>
      )}

      <button
        onClick={toggleExport}
        className={`w-full px-3 py-1.5 rounded-md transition text-xs font-medium ${
          exporting ? 'bg-red-600 hover:bg-red-500' : 'bg-slate-700 hover:bg-slate-600'
        }`}
      >
        {exporting ? '● Stop & Save Video' : '⬤ Record Orbit Video'}
      </button>
    </div>
  )
}
