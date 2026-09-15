// Section 6.1 -- Renderer (background layer).
// Full-viewport Three.js canvas mounted behind all UI panels. Fetches element
// geometry from GET /api/project/{id}/model and builds wall meshes from it.
// Orbit controls, camera presets, and per-layer visibility (by element type --
// "wall" brickwork vs. "cladding" steel-frame, the shed-envelope scope has no
// floors to toggle) are exposed imperatively (via ref) so the RendererControls
// panel (Section 6.2) can drive this component without either one needing to
// own the other's state.
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { CSS2DRenderer, CSS2DObject } from 'three/examples/jsm/renderers/CSS2DRenderer.js'
import { getProjectModel } from '../api/client'

// Element type -> the border/text color its floating annotation uses, matching
// the mesh color for that gap so a label and the gap it describes read as
// one thing. Only "open gap" types (needing steel cladding) get annotated --
// matching the reference render's own "CLEAR GAP" / "RIDGE GAP" callouts,
// which only ever label a gap, never a finished wall/roof.
const ANNOTATION_COLOR = {
  cladding: '#38bdf8',
  gable_infill: '#c4b5fd',
}

// Element type -> color, matching the reference render's palette. Brown =
// the real, finished brick envelope. Translucent cyan/purple are OPEN GAPS
// still needing steel cladding to close in -- not cladding that's already
// there -- matching the reference's own "7'-0" CLEAR GAP" / "12'-6" RIDGE
// GAP" callouts on the long-wall and gable-end gaps respectively. The roof
// deck itself is solid/opaque: unlike the wall-top gaps, it reads as
// finished in the reference render.
const TYPE_COLOR = {
  wall: 0xc2703f,
  cladding: 0x38bdf8, // long-wall clear gap (wall-top to eaves) -- open, not yet clad
  gable_infill: 0x9370d8, // gable-end triangular gap (wall-top to ridge) -- open, not yet clad
  roof: 0x8a8f98, // finished roof deck -- opaque, not a gap
  footing: 0x6b7280,
  column: 0x9ca3af,
  steel_column: 0x334155, // the real portal-frame column (FFL to eaves) -- dark steel-blue,
  // deliberately distinct from the pale concrete "column" pedestal below it
}

// Confidence -> color override. "calibrated"/"illustrative" use the type
// color above; anything else (geometry the backend couldn't calibrate, or
// -- for footing/column -- whose along-length spacing is a uniform-spacing
// assumption rather than a real per-bay measurement, see
// foundation_analysis.py) is tinted amber so low-confidence elements are
// visually distinguishable, per BUILD.md Section 11's "source flag ...
// visually distinguish confidence levels".
const LOW_CONFIDENCE_COLOR = 0xf59e0b
const LOW_CONFIDENCE_FLAGS = new Set(['no_footprint', 'no_area_reference', 'uncalibrated'])

// Presets are DIRECTIONS from the model's center, not absolute positions --
// real wall coordinates come straight from calibrated PDF positions and are
// rarely anywhere near world origin (e.g. one sample sits at x:7-47, z:9-77).
// A fixed absolute position framed nothing but empty grid for such a model.
// The actual distance is computed per-model from its bounding sphere in
// fitCameraToModel below, so this scales to buildings of any size.
const CAMERA_PRESETS = {
  iso: { dir: [1, 0.9, 1], label: 'Isometric' },
  top: { dir: [0.001, 1, 0.001], label: 'Top' }, // near-vertical, not exact (gimbal-safe)
  front: { dir: [0, 0.35, 1], label: 'Front' },
  // Looks along the building's LENGTH (world X) at the gable end -- the only
  // angle that shows the roof's triangular profile without foreshortening
  // it into the depth axis. "Front" looks along Z (the width/ridge axis
  // instead), so a shallow-pitched ridge ends up nearly edge-on there and
  // the peak reads as flat even though the geometry genuinely rises.
  side: { dir: [1, 0.35, 0], label: 'Side' },
}
const DEFAULT_RADIUS = 30 // used only before any model has loaded

const ThreeRenderer = forwardRef(function ThreeRenderer({ projectId, completedFraction, onLoaded, onError }, ref) {
  const mountRef = useRef(null)
  const stateRef = useRef(null) // holds all mutable three.js state across renders
  const [layerTypes, setLayerTypes] = useState([])

  // --- One-time scene setup -------------------------------------------------
  useEffect(() => {
    const mount = mountRef.current
    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x090c14)

    const camera = new THREE.PerspectiveCamera(
      50,
      mount.clientWidth / mount.clientHeight,
      0.1,
      2000
    )
    camera.position.set(DEFAULT_RADIUS, DEFAULT_RADIUS, DEFAULT_RADIUS)

    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setSize(mount.clientWidth, mount.clientHeight)
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    mount.appendChild(renderer.domElement)

    // Floating HTML labels (3D-space annotations) layered on top of the
    // WebGL canvas -- CSS2DRenderer projects each CSS2DObject's world
    // position to screen space every frame, so labels track the model
    // through orbit/zoom/pan for free. pointer-events:none so the label
    // layer never blocks OrbitControls' drag handling on the canvas below.
    const labelRenderer = new CSS2DRenderer()
    labelRenderer.setSize(mount.clientWidth, mount.clientHeight)
    labelRenderer.domElement.style.position = 'absolute'
    labelRenderer.domElement.style.top = '0'
    labelRenderer.domElement.style.left = '0'
    labelRenderer.domElement.style.pointerEvents = 'none'
    mount.appendChild(labelRenderer.domElement)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true
    controls.target.set(0, 0, 0)
    controls.autoRotate = false
    controls.autoRotateSpeed = 2.0

    scene.add(new THREE.AmbientLight(0xffffff, 0.55))
    const sun = new THREE.DirectionalLight(0xfff4e6, 0.85)
    sun.position.set(50, 80, 30)
    scene.add(sun)
    // A cool fill light from the opposite side keeps shadowed faces legible
    // instead of going flat black -- a plain single-light box read as a
    // "CAD wireframe" rather than a real massing model.
    const fill = new THREE.DirectionalLight(0x60a5fa, 0.35)
    fill.position.set(-40, 30, -60)
    scene.add(fill)

    const grid = new THREE.GridHelper(200, 40, 0x1e3a5f, 0x101d33)
    scene.add(grid)

    const wallGroup = new THREE.Group()
    scene.add(wallGroup)

    const labelGroup = new THREE.Group()
    scene.add(labelGroup)

    let frameId
    const clock = new THREE.Clock()
    const animate = () => {
      frameId = requestAnimationFrame(animate)
      controls.update(clock.getDelta())
      renderer.render(scene, camera)
      labelRenderer.render(scene, camera)
    }
    animate()

    const handleResize = () => {
      camera.aspect = mount.clientWidth / mount.clientHeight
      camera.updateProjectionMatrix()
      renderer.setSize(mount.clientWidth, mount.clientHeight)
      labelRenderer.setSize(mount.clientWidth, mount.clientHeight)
    }
    window.addEventListener('resize', handleResize)

    stateRef.current = {
      scene,
      camera,
      renderer,
      labelRenderer,
      controls,
      wallGroup,
      labelGroup,
      mediaRecorder: null,
      modelCenter: new THREE.Vector3(0, 0, 0),
      modelRadius: DEFAULT_RADIUS,
      framedProjectId: null,
    }
    return () => {
      cancelAnimationFrame(frameId)
      window.removeEventListener('resize', handleResize)
      controls.dispose()
      renderer.dispose()
      mount.removeChild(renderer.domElement)
      mount.removeChild(labelRenderer.domElement)
      stateRef.current = null
    }
  }, [])

  // --- Camera framing: relative to the model's actual bounding sphere, ------
  // --- never a hardcoded absolute position -----------------------------------
  const applyCameraPreset = (name) => {
    const preset = CAMERA_PRESETS[name]
    const s = stateRef.current
    if (!preset || !s) return
    const { camera, controls, modelCenter, modelRadius } = s

    // Distance such that a sphere of modelRadius fits within the vertical FOV,
    // with headroom (1.6x) so the model isn't touching the viewport edges.
    const fovRad = THREE.MathUtils.degToRad(camera.fov)
    const distance = (modelRadius / Math.sin(fovRad / 2)) * 1.6

    const dir = new THREE.Vector3(...preset.dir).normalize()
    camera.position.copy(modelCenter).addScaledVector(dir, distance)
    controls.target.copy(modelCenter)
    camera.lookAt(modelCenter)
  }

  // --- Load model whenever projectId or completedFraction changes -----------
  // NOTE: onLoaded/onError MUST be referentially stable (wrapped in useCallback
  // by the caller) -- this effect depends on them, and an inline arrow function
  // passed from the parent would re-trigger it on every parent re-render,
  // continuously refetching and rebuilding every mesh from scratch. That exact
  // bug silently undid any layer-visibility toggle within about one render
  // cycle before App.jsx's onError got memoized.
  useEffect(() => {
    if (!projectId || !stateRef.current) return
    let cancelled = false

    getProjectModel(projectId, completedFraction)
      .then((data) => {
        if (cancelled || !stateRef.current) return
        const { wallGroup } = stateRef.current
        wallGroup.clear()

        const KNOWN_TYPES = new Set(['wall', 'cladding', 'roof', 'footing', 'column', 'gable_infill', 'steel_column'])
        // Open-gap types render translucent -- they mark envelope not yet
        // closed in (still needing steel cladding), per the reference
        // render's own "CLEAR GAP" / "RIDGE GAP" callouts. wall/roof/
        // footing/column are real finished elements, rendered solid.
        const OPEN_GAP_TYPES = new Set(['cladding', 'gable_infill'])
        const layers = new Set()
        for (const el of data.elements) {
          if (!KNOWN_TYPES.has(el.type) || !el.dimensions) continue
          layers.add(el.type)

          const { length, thickness, height } = el.dimensions
          const isOpenGap = OPEN_GAP_TYPES.has(el.type)
          const isSteel = el.type === 'steel_column'
          const color = LOW_CONFIDENCE_FLAGS.has(el.confidence)
            ? LOW_CONFIDENCE_COLOR
            : (TYPE_COLOR[el.type] ?? TYPE_COLOR.wall)
          const material = new THREE.MeshStandardMaterial(
            isOpenGap
              ? { color, transparent: true, opacity: 0.45, roughness: 0.3, metalness: 0.2, side: THREE.DoubleSide }
              : isSteel
                ? { color, roughness: 0.4, metalness: 0.8 } // real steel frame member -- reads metallic
                : { color, roughness: 0.85, metalness: 0.05 }
          )

          let geometry
          if (el.type === 'gable_infill') {
            // A triangle, not a box: base = `length` (building width) along
            // local X, apex at `height` (eaves-to-ridge rise) along local Y,
            // extruded by `thickness` along local Z -- same axis convention
            // BoxGeometry uses, so the same position/rotation from the
            // backend places it identically to how a box would sit here.
            // extrude_gable_infill() stores position.y as the triangle's
            // BASE (eaves level), not a box center, so unlike every other
            // element this one is built with its base at local Y=0, not
            // straddling the origin.
            const halfBase = Math.max(length, 0.01) / 2
            const apex = Math.max(height, 0.01)
            const shape = new THREE.Shape()
            shape.moveTo(-halfBase, 0)
            shape.lineTo(halfBase, 0)
            shape.lineTo(0, apex)
            shape.closePath()
            geometry = new THREE.ExtrudeGeometry(shape, { depth: Math.max(thickness, 0.01), bevelEnabled: false })
            geometry.translate(0, 0, -Math.max(thickness, 0.01) / 2) // center the extrusion, like a box
          } else {
            geometry = new THREE.BoxGeometry(Math.max(length, 0.01), Math.max(height, 0.01), Math.max(thickness, 0.01))
          }

          const mesh = new THREE.Mesh(geometry, material)
          mesh.position.set(el.position.x, el.position.y, el.position.z)
          // Roof panels tilt about X (pitch) in addition to the usual Y yaw --
          // order matters (X then Y) to match the rotation this angle was
          // derived for in extrusion.py's extrude_roof_panels.
          mesh.rotation.x = THREE.MathUtils.degToRad(el.rotation?.x ?? 0)
          mesh.rotation.y = THREE.MathUtils.degToRad(el.rotation?.y ?? 0)
          mesh.userData.layerType = el.type
          wallGroup.add(mesh)
        }

        // Floating 3D-space annotations, one per open-gap element that has a
        // label (long-wall clear gaps, gable ridge gaps) -- levels are
        // derived from the element's own position/height, not a separate
        // fetch, since cladding stores position.y as its box CENTER while
        // gable_infill stores it as the triangle's BASE (see
        // extrude_gable_infill's docstring); each needs its own low/high math.
        const { labelGroup } = stateRef.current
        labelGroup.clear()
        for (const el of data.elements) {
          const annotationColor = ANNOTATION_COLOR[el.type]
          if (!annotationColor || !el.label || !el.dimensions) continue

          const gapHeight = el.dimensions.height
          const low = el.type === 'gable_infill' ? el.position.y : el.position.y - gapHeight / 2
          const high = low + gapHeight

          const div = document.createElement('div')
          Object.assign(div.style, {
            background: 'rgba(15, 27, 46, 0.9)',
            border: `1px solid ${annotationColor}`,
            borderRadius: '4px',
            padding: '3px 6px',
            fontSize: '11px',
            fontFamily: 'system-ui, sans-serif',
            color: annotationColor,
            whiteSpace: 'nowrap',
          })
          div.textContent = `${el.label}: ${gapHeight.toFixed(1)}' GAP (+${low.toFixed(1)}' to +${high.toFixed(1)}')`

          const labelObj = new CSS2DObject(div)
          labelObj.position.set(el.position.x, el.position.y, el.position.z)
          labelObj.userData.layerType = el.type
          labelGroup.add(labelObj)
        }

        // Auto-fit: frame the camera around whatever actually loaded, instead
        // of leaving it wherever it was (or at the pre-load default) -- a
        // model whose coordinates sit far from the origin would otherwise
        // render as an empty grid until the user manually clicked a preset.
        // Only do this on the FIRST load per project, though -- re-fitting
        // every time a progress-preview fraction changes would zoom the
        // camera in on whatever tiny bit of the building currently exists
        // (e.g. just the footings at 5%) instead of letting the user watch
        // it grow inside a fixed frame, which reads much better.
        const s = stateRef.current
        if (s.framedProjectId !== projectId) {
          if (wallGroup.children.length > 0) {
            const box = new THREE.Box3().setFromObject(wallGroup)
            const center = box.getCenter(new THREE.Vector3())
            const size = box.getSize(new THREE.Vector3())
            s.modelCenter = center
            s.modelRadius = Math.max(size.length() / 2, 1) // avoid a zero-radius single-wall edge case
          } else {
            s.modelCenter = new THREE.Vector3(0, 0, 0)
            s.modelRadius = DEFAULT_RADIUS
          }
          applyCameraPreset('iso')
          s.framedProjectId = projectId
        }

        setLayerTypes([...layers].sort())
        onLoaded?.(data)
      })
      .catch((err) => onError?.(err))

    return () => {
      cancelled = true
    }
  }, [projectId, completedFraction, onLoaded, onError])

  // --- Imperative API for RendererControls -----------------------------------
  useImperativeHandle(ref, () => ({
    setAutoRotate(enabled) {
      if (stateRef.current) stateRef.current.controls.autoRotate = enabled
    },
    setAutoRotateSpeed(speed) {
      if (stateRef.current) stateRef.current.controls.autoRotateSpeed = speed
    },
    setCameraPreset(name) {
      applyCameraPreset(name)
    },
    setLayerVisible(layerType, visible) {
      if (!stateRef.current) return
      for (const mesh of stateRef.current.wallGroup.children) {
        if (mesh.userData.layerType === layerType) mesh.visible = visible
      }
      // Hide a gap's annotation along with the gap itself -- a label for a
      // mesh the user just turned off would float there with nothing to
      // point at.
      for (const label of stateRef.current.labelGroup.children) {
        if (label.userData.layerType === layerType) label.visible = visible
      }
    },
    startExport() {
      if (!stateRef.current) return null
      const { renderer } = stateRef.current
      const stream = renderer.domElement.captureStream(30)
      const recorder = new MediaRecorder(stream, { mimeType: 'video/webm' })
      const chunks = []
      recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data)
      recorder.onstop = () => {
        const blob = new Blob(chunks, { type: 'video/webm' })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `model-orbit-${Date.now()}.webm`
        a.click()
        URL.revokeObjectURL(url)
      }
      recorder.start()
      stateRef.current.mediaRecorder = recorder
      return recorder
    },
    stopExport() {
      stateRef.current?.mediaRecorder?.stop()
    },
    getLayerTypes() {
      return layerTypes
    },
  }))

  return <div ref={mountRef} className="absolute inset-0" />
})

export default ThreeRenderer
