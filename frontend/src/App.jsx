import { useCallback, useRef, useState } from 'react'
import ThreeRenderer from './components/ThreeRenderer'
import RendererControls from './components/RendererControls'
import EnvelopeReportPanel from './components/EnvelopeReportPanel'
import ProjectReportPanel from './components/ProjectReportPanel'
import CrewPlanPanel from './components/CrewPlanPanel'
import PaceModule from './components/PaceModule'
import AnswerPopup from './components/AnswerPopup'
import SuggestionsStrip from './components/SuggestionsStrip'
import ProgressUpload from './components/ProgressUpload'
import UploadScreen from './components/UploadScreen'

// Shared takeoff inputs (brick size, mortar ratio, mason/helper count) --
// lifted out of EnvelopeReportPanel so every panel that derives material
// figures from the same project (Envelope Report, Project Report + its
// email/CSV export, Crew Plan) uses the SAME values. Each panel used to own
// its own copy of these, which meant tuning brick size in one place had no
// effect anywhere else -- confirmed live: setting brick length to 20" here
// showed 5,871 bricks in the Envelope panel while the Project Report (and
// therefore the emailed report/CSV) silently kept showing 12,760, computed
// from the untouched default 9" brick -- same project, two different
// numbers, with no indication either was stale.
const TAKEOFF_DEFAULTS = {
  brickLength: 9,
  brickWidth: 4,
  brickHeight: 3,
  cementParts: 1,
  sandParts: 5,
  masonCount: 5,
  helperCount: 3,
}

export default function App() {
  const [projectId, setProjectId] = useState(null)
  const [layerTypes, setLayerTypes] = useState([])
  const [previewFraction, setPreviewFraction] = useState(null)
  const [paceResult, setPaceResult] = useState(null)
  const [lastTeamSize, setLastTeamSize] = useState(null)
  const [renderError, setRenderError] = useState(null)
  const [takeoffInputs, setTakeoffInputs] = useState(TAKEOFF_DEFAULTS)
  const rendererRef = useRef(null)

  const takeoffParams = {
    brick_length_in: Number(takeoffInputs.brickLength),
    brick_width_in: Number(takeoffInputs.brickWidth),
    brick_height_in: Number(takeoffInputs.brickHeight),
    cement_parts: Number(takeoffInputs.cementParts),
    sand_parts: Number(takeoffInputs.sandParts),
    mason_count: Number(takeoffInputs.masonCount),
    helper_count: Number(takeoffInputs.helperCount),
  }

  const handleImported = (result) => setProjectId(result.project_id)

  const handleModelLoaded = useCallback((data) => {
    // Shed-envelope scope has no floors -- the real distinction to toggle is
    // element type: "wall" (brickwork) vs. "cladding" (illustrative steel frame).
    const types = [...new Set(data.elements.map((e) => e.type))].sort()
    setLayerTypes(types)
  }, [])

  // Must be memoized like handleModelLoaded above -- ThreeRenderer's model-loading
  // effect depends on this callback's identity. An inline arrow function here
  // gets a new identity every render, which re-triggers that effect on every
  // App re-render (including the one setFloorIndices itself causes), refetching
  // and rebuilding every wall mesh from scratch in a tight loop. That silently
  // wiped out any layer-visibility toggle within ~1 render cycle -- confirmed by
  // instrumenting the effect and counting 17 unwanted re-fires in one test run.
  const handleModelError = useCallback((err) => {
    setRenderError(err?.message ?? 'Failed to load model')
  }, [])

  const handlePaceResult = (result, { teamSize }) => {
    setPaceResult(result)
    setLastTeamSize(teamSize)
  }

  if (!projectId) {
    return <UploadScreen onImported={handleImported} />
  }

  return (
    <div className="relative w-screen h-screen overflow-hidden">
      <ThreeRenderer
        ref={rendererRef}
        projectId={projectId}
        completedFraction={previewFraction}
        onLoaded={handleModelLoaded}
        onError={handleModelError}
      />

      {/* Left: viewing the model itself -- camera/layers + the real extracted
          dimension/material report. Right: the AI prediction + progress-tracking
          workflow, a separate concern from just looking at the geometry. Split
          across both sides instead of stacking everything in one column, which
          used to push the lower panels off-screen on shorter viewports. */}
      <div className="absolute top-4 left-4 w-72 flex flex-col gap-3 z-10 max-h-[calc(100vh-2rem)] overflow-y-auto">
        <RendererControls rendererRef={rendererRef} layerTypes={layerTypes} />
        <EnvelopeReportPanel projectId={projectId} inputs={takeoffInputs} onInputsChange={setTakeoffInputs} />
        <ProjectReportPanel projectId={projectId} takeoffParams={takeoffParams} />
      </div>

      <div className="absolute top-4 right-4 w-72 flex flex-col gap-3 z-10 max-h-[calc(100vh-2rem)] overflow-y-auto">
        <PaceModule
          projectId={projectId}
          onResult={handlePaceResult}
          completedFraction={previewFraction}
          inputs={takeoffInputs}
          onInputsChange={setTakeoffInputs}
        />
        <AnswerPopup result={paceResult} />
        <CrewPlanPanel projectId={projectId} takeoffParams={takeoffParams} />
        <SuggestionsStrip
          projectId={projectId}
          paceResult={paceResult}
          teamSize={lastTeamSize}
          daysRequired={paceResult?.days_required}
        />
        <ProgressUpload projectId={projectId} onPreview={setPreviewFraction} previewFraction={previewFraction} />
      </div>

      {renderError && (
        <div className="absolute bottom-4 left-4 right-4 z-10 rounded-md bg-red-950/90 border border-red-700 px-3 py-2 text-xs text-red-300">
          {renderError}
        </div>
      )}
    </div>
  )
}
