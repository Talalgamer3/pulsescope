import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import gsap from "gsap";
import {
  Activity,
  Box,
  Compass,
  Eye,
  GitBranch,
  Layers,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  SlidersHorizontal,
  Sparkles,
  Target,
} from "lucide-react";
import type {
  CutOrder,
  DiagnosticEvent,
  DoomscrollerThought,
  FlightReportJSON,
} from "../types/flight";
import { formatShortSec } from "../utils/timecode";
import {
  createTelemetrySampler,
  type MomentInsight,
} from "./terrain3d/telemetrySampler";
import {
  buildTerrainWorld,
  MAX_H,
  TERRAIN_W,
  type BuiltTerrainScene,
  type InteractiveBeaconMeta,
} from "./terrain3d/terrainGeometry";

interface RetentionTerrain3DProps {
  report: FlightReportJSON;
  selectedDiagnostic: DiagnosticEvent | null;
  videoRef: React.RefObject<HTMLVideoElement>;
  cutOrders?: CutOrder[];
  selectedCutOrderId?: string | null;
  onSelectCutOrder?: (order: CutOrder) => void;
  criticalThoughts?: DoomscrollerThought[];
  onSeekToThought?: (sec: number) => void;
}

type CameraPreset = "overview" | "cliff" | "audio" | "top";

interface HoverState {
  x: number;
  y: number;
  insight: MomentInsight;
  beaconLabel: string | null;
}

export const RetentionTerrain3D: React.FC<RetentionTerrain3DProps> = ({
  report,
  selectedDiagnostic,
  videoRef,
  cutOrders = [],
  selectedCutOrderId = null,
  onSelectCutOrder,
  criticalThoughts = [],
  onSeekToThought,
}) => {
  const [mode, setMode] = useState<"3d" | "2d">("3d");
  const [webglFailed, setWebglFailed] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const [activePreset, setActivePreset] = useState<CameraPreset>("overview");
  const [isPlaying, setIsPlaying] = useState(false);

  // Live toggleable 3D telemetry layers
  const [showAudio, setShowAudio] = useState(true);
  const [showThreshold, setShowThreshold] = useState(true);
  const [showStream, setShowStream] = useState(true);
  const [showArcs, setShowArcs] = useState(true);

  const [hoverState, setHoverState] = useState<HoverState | null>(null);

  const hostRef = useRef<HTMLDivElement | null>(null);
  const canvas2dRef = useRef<HTMLCanvasElement | null>(null);
  const tcLabelRef = useRef<HTMLDivElement | null>(null);

  // Refs to live Three.js objects for instant layer toggles & GSAP camera moves without rebuilding
  const builtRef = useRef<BuiltTerrainScene | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);

  // Latest callbacks in refs so Three.js pointer listeners never go stale
  const onSelectCutOrderRef = useRef(onSelectCutOrder);
  const onSeekToThoughtRef = useRef(onSeekToThought);
  onSelectCutOrderRef.current = onSelectCutOrder;
  onSeekToThoughtRef.current = onSeekToThought;

  const sampler = useMemo(() => createTelemetrySampler(report), [report]);
  const duration = sampler.duration;
  const psy = report.layer4_psychophysics;

  const seekToFraction = useCallback(
    (frac: number) => {
      const vid = videoRef.current;
      if (!vid) return;
      const clamped = Math.max(0, Math.min(1, frac));
      const maxT =
        Number.isFinite(vid.duration) && vid.duration > 0 ? vid.duration : duration;
      vid.currentTime = clamped * maxT;
    },
    [videoRef, duration]
  );

  const togglePlayPause = () => {
    const vid = videoRef.current;
    if (!vid) return;
    if (vid.paused || vid.ended) {
      void vid.play();
    } else {
      vid.pause();
    }
  };

  // Sync play/pause indicator when expanded
  useEffect(() => {
    const vid = videoRef.current;
    if (!vid) return;
    const sync = () => setIsPlaying(!vid.paused && !vid.ended);
    sync();
    vid.addEventListener("play", sync);
    vid.addEventListener("pause", sync);
    vid.addEventListener("ended", sync);
    return () => {
      vid.removeEventListener("play", sync);
      vid.removeEventListener("pause", sync);
      vid.removeEventListener("ended", sync);
    };
  }, [videoRef, report]);

  // Escape key closes expanded 3D studio mode
  useEffect(() => {
    if (!isExpanded) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsExpanded(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isExpanded]);

  // Instant layer visibility toggles (zero scene rebuild)
  useEffect(() => {
    const built = builtRef.current;
    if (!built) return;
    built.audioGroup.visible = showAudio;
    built.thresholdGroup.visible = showThreshold;
    built.particlesPoints.visible = showStream;
    built.arcsGroup.visible = showArcs;
  }, [showAudio, showThreshold, showStream, showArcs]);

  // GSAP Smooth Camera Preset Choreography
  const flyToPreset = useCallback(
    (preset: CameraPreset) => {
      setActivePreset(preset);
      const cam = cameraRef.current;
      const ctrl = controlsRef.current;
      if (!cam || !ctrl) return;

      const cliffX = -TERRAIN_W / 2 + sampler.dropoffCliffU * TERRAIN_W;
      const cliffY = sampler.elevationAt(sampler.dropoffCliffU, 0, MAX_H);

      const targets: Record<
        CameraPreset,
        { pos: [number, number, number]; look: [number, number, number] }
      > = {
        overview: {
          pos: [0.6, isExpanded ? 6.6 : 6.1, isExpanded ? 11.4 : 12.6],
          look: [0, 1.05, 0],
        },
        cliff: {
          pos: [cliffX + 2.4, Math.max(2.6, cliffY + 2.1), 5.6],
          look: [cliffX, Math.max(0.8, cliffY * 0.72), 0],
        },
        audio: {
          pos: [-1.8, 2.25, 10.6],
          look: [0, 0.78, 1.5],
        },
        top: {
          pos: [0, 14.8, 2.8],
          look: [0, 0.5, 0],
        },
      };

      const { pos, look } = targets[preset];
      gsap.killTweensOf(cam.position);
      gsap.killTweensOf(ctrl.target);

      gsap.to(cam.position, {
        x: pos[0],
        y: pos[1],
        z: pos[2],
        duration: 0.95,
        ease: "power3.inOut",
      });
      gsap.to(ctrl.target, {
        x: look[0],
        y: look[1],
        z: look[2],
        duration: 0.95,
        ease: "power3.inOut",
        onUpdate: () => ctrl.update(),
      });
    },
    [sampler, isExpanded]
  );

  const effectiveMode = webglFailed ? "2d" : mode;

  // =========================================================================
  // 1. Museum-Grade 3D Architectural Retention Terrain (Three.js + IBL + GLSL)
  // =========================================================================
  useEffect(() => {
    if (effectiveMode !== "3d") return;
    const host = hostRef.current;
    if (!host) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
    } catch {
      setWebglFailed(true);
      return;
    }

    const rect = host.getBoundingClientRect();
    const width = Math.max(320, Math.floor(rect.width));
    const height = Math.max(140, Math.floor(rect.height));

    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.setSize(width, height, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.domElement.className = "terrain-canvas-el";
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#F3F1EC");
    scene.fog = new THREE.FogExp2("#F3F1EC", 0.017);

    // Procedural Studio IBL Environment (zero external network assets!)
    const pmrem = new THREE.PMREMGenerator(renderer);
    const roomEnv = new RoomEnvironment();
    const envRT = pmrem.fromScene(roomEnv, 0.04);
    scene.environment = envRT.texture;
    roomEnv.dispose();
    pmrem.dispose();

    const camera = new THREE.PerspectiveCamera(31, width / height, 0.1, 120);
    camera.position.set(0.6, isExpanded ? 6.6 : 6.1, isExpanded ? 11.4 : 12.6);
    cameraRef.current = camera;

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, 1.05, 0);
    controls.enableDamping = true;
    controls.dampingFactor = 0.075;
    controls.maxPolarAngle = Math.PI * 0.485;
    controls.minPolarAngle = 0.12;
    controls.minDistance = 4.2;
    controls.maxDistance = 24.0;
    controls.enablePan = true;
    controls.update();
    controlsRef.current = controls;

    // Warm Anthropic Editorial Studio Three-Point Lighting
    const hemi = new THREE.HemisphereLight(0xfffcf5, 0xd8cec0, 0.95);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xfff5e8, 1.45);
    keyLight.position.set(7.5, 13.5, 8.5);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.width = 1024;
    keyLight.shadow.mapSize.height = 1024;
    keyLight.shadow.camera.near = 2;
    keyLight.shadow.camera.far = 36;
    keyLight.shadow.camera.left = -10;
    keyLight.shadow.camera.right = 10;
    keyLight.shadow.camera.top = 7;
    keyLight.shadow.camera.bottom = -7;
    keyLight.shadow.bias = -0.0005;
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0xe5efe9, 0.65);
    rimLight.position.set(-9, 6.5, -8);
    scene.add(rimLight);

    // Build all 3D geometry layers
    const built = buildTerrainWorld(
      scene,
      report,
      sampler,
      selectedDiagnostic,
      cutOrders,
      selectedCutOrderId,
      criticalThoughts
    );
    builtRef.current = built;

    // Apply current toggle states
    built.audioGroup.visible = showAudio;
    built.thresholdGroup.visible = showThreshold;
    built.particlesPoints.visible = showStream;
    built.arcsGroup.visible = showArcs;

    // Raycaster for crisp hover HUD & click-to-seek / beacon selection
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const clickPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.6);
    const hitPt = new THREE.Vector3();

    let downX = 0;
    let downY = 0;
    let lastHoverMs = 0;

    const handlePointerDown = (e: PointerEvent) => {
      downX = e.clientX;
      downY = e.clientY;
    };

    const handlePointerMove = (e: PointerEvent) => {
      const now = performance.now();
      if (now - lastHoverMs < 32) return;
      lastHoverMs = now;

      const b = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - b.left) / b.width) * 2 - 1;
      pointer.y = -((e.clientY - b.top) / b.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);

      // 1. Check interactive beacons first
      const beaconHits = raycaster.intersectObjects(built.interactiveMeshes, false);
      if (beaconHits.length > 0) {
        const meta = beaconHits[0].object.userData.beacon as
          | InteractiveBeaconMeta
          | undefined;
        if (meta) {
          renderer.domElement.style.cursor = "pointer";
          setHoverState({
            x: e.clientX - b.left,
            y: e.clientY - b.top,
            insight: sampler.getMomentInsight(meta.sec, cutOrders, report.diagnostics),
            beaconLabel: meta.label,
          });
          return;
        }
      }

      // 2. Check main 3D terrain surface
      const hits = raycaster.intersectObject(built.terrainTopMesh, false);
      if (hits.length > 0) {
        const u = Math.max(0, Math.min(1, (hits[0].point.x + TERRAIN_W / 2) / TERRAIN_W));
        const sec = u * duration;
        renderer.domElement.style.cursor = "crosshair";
        setHoverState({
          x: e.clientX - b.left,
          y: e.clientY - b.top,
          insight: sampler.getMomentInsight(sec, cutOrders, report.diagnostics),
          beaconLabel: null,
        });
      } else {
        renderer.domElement.style.cursor = "grab";
        setHoverState(null);
      }
    };

    const handlePointerLeave = () => {
      setHoverState(null);
    };

    const handlePointerUp = (e: PointerEvent) => {
      // Only treat as click if pointer barely moved (OrbitControls handles drags)
      if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return;

      const b = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - b.left) / b.width) * 2 - 1;
      pointer.y = -((e.clientY - b.top) / b.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);

      const beaconHits = raycaster.intersectObjects(built.interactiveMeshes, false);
      if (beaconHits.length > 0) {
        const meta = beaconHits[0].object.userData.beacon as
          | InteractiveBeaconMeta
          | undefined;
        if (meta) {
          seekToFraction(meta.sec / duration);
          if (meta.kind === "cut_order" && meta.cutOrder) {
            onSelectCutOrderRef.current?.(meta.cutOrder);
          } else if (meta.kind === "doom_thought") {
            onSeekToThoughtRef.current?.(meta.sec);
          }
          return;
        }
      }

      const hits = raycaster.intersectObject(built.terrainTopMesh, false);
      let targetX: number | null = null;
      if (hits.length > 0) {
        targetX = hits[0].point.x;
      } else if (raycaster.ray.intersectPlane(clickPlane, hitPt)) {
        targetX = hitPt.x;
      }
      if (targetX !== null) {
        const u = (targetX + TERRAIN_W / 2) / TERRAIN_W;
        seekToFraction(u);
      }
    };

    renderer.domElement.addEventListener("pointerdown", handlePointerDown);
    renderer.domElement.addEventListener("pointermove", handlePointerMove);
    renderer.domElement.addEventListener("pointerleave", handlePointerLeave);
    renderer.domElement.addEventListener("pointerup", handlePointerUp);

    const ro = new ResizeObserver(() => {
      const r = host.getBoundingClientRect();
      const nw = Math.max(320, Math.floor(r.width));
      const nh = Math.max(140, Math.floor(r.height));
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, nh, false);
    });
    ro.observe(host);

    // Smooth animation loop with automatic pause when tab is hidden
    let rafId = 0;
    const clock = new THREE.Clock();

    const renderLoop = () => {
      rafId = requestAnimationFrame(renderLoop);
      if (document.hidden) return;

      const elapsed = clock.getElapsedTime();
      controls.update();

      const vid = videoRef.current;
      const curT = vid ? vid.currentTime || 0 : 0;
      const u = Math.max(0, Math.min(1, curT / duration));
      const px = -TERRAIN_W / 2 + u * TERRAIN_W;
      const py = sampler.elevationAt(u, 0, MAX_H);

      built.playheadGroup.position.x = px;
      built.playheadOrb.position.y = py + 0.16;
      built.playheadRing.position.y = py + 0.07;
      const pulse = 1.0 + Math.sin(elapsed * 4.2) * 0.12;
      built.playheadRing.scale.set(pulse, pulse, 1);

      if (built.cliffRing) {
        const cPulse = 1.0 + Math.sin(elapsed * 3.0) * 0.22;
        built.cliffRing.scale.set(cPulse, cPulse, 1);
      }

      built.terrainUniforms.uPlayheadX.value = px;
      built.terrainUniforms.uTime.value = elapsed;
      built.particlesUniforms.uTime.value = elapsed;
      built.particlesUniforms.uPlayheadU.value = u;

      if (tcLabelRef.current) {
        tcLabelRef.current.textContent = `${formatShortSec(curT)} / ${formatShortSec(duration)}`;
      }

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(renderLoop);

    return () => {
      cancelAnimationFrame(rafId);
      gsap.killTweensOf(camera.position);
      gsap.killTweensOf(controls.target);
      ro.disconnect();
      controls.dispose();
      renderer.domElement.removeEventListener("pointerdown", handlePointerDown);
      renderer.domElement.removeEventListener("pointermove", handlePointerMove);
      renderer.domElement.removeEventListener("pointerleave", handlePointerLeave);
      renderer.domElement.removeEventListener("pointerup", handlePointerUp);
      envRT.dispose();
      for (const item of built.disposables) item.dispose();
      builtRef.current = null;
      cameraRef.current = null;
      controlsRef.current = null;
      renderer.dispose();
      if (renderer.domElement.parentNode === host) {
        host.removeChild(renderer.domElement);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    effectiveMode,
    report,
    sampler,
    selectedDiagnostic,
    cutOrders,
    selectedCutOrderId,
    criticalThoughts,
    duration,
    videoRef,
    seekToFraction,
  ]);

  // =========================================================================
  // 2. Clean 2D Editorial Scrub Bar (1-click toggle or WebGL fallback)
  // =========================================================================
  useEffect(() => {
    if (effectiveMode !== "2d") return;
    const cv = canvas2dRef.current;
    const host = hostRef.current;
    if (!cv || !host) return;

    let rafId = 0;
    const draw2d = () => {
      const rect = host.getBoundingClientRect();
      const w = Math.max(300, Math.floor(rect.width));
      const h = Math.max(110, Math.floor(rect.height));
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (cv.width !== Math.floor(w * dpr) || cv.height !== Math.floor(h * dpr)) {
        cv.width = Math.floor(w * dpr);
        cv.height = Math.floor(h * dpr);
      }

      const ctx = cv.getContext("2d");
      if (ctx) {
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.fillStyle = "#F3F1EC";
        ctx.fillRect(0, 0, w, h);

        const padX = 16;
        const padTop = 22;
        const padBot = 20;
        const pw = w - padX * 2;
        const ph = h - padTop - padBot;

        if (selectedDiagnostic) {
          const sx0 = padX + (selectedDiagnostic.start_sec / duration) * pw;
          const sx1 = Math.max(
            sx0 + 6,
            padX + (selectedDiagnostic.end_sec / duration) * pw
          );
          ctx.fillStyle = "rgba(217, 119, 87, 0.16)";
          ctx.fillRect(sx0, padTop, sx1 - sx0, ph);
        }

        // Required APV dashed target line
        const reqY = padTop + ph - sampler.requiredApvNorm * ph;
        ctx.save();
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = "rgba(217, 119, 87, 0.55)";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(padX, reqY);
        ctx.lineTo(padX + pw, reqY);
        ctx.stroke();
        ctx.restore();

        // Smooth attention ribbon area
        ctx.beginPath();
        ctx.moveTo(padX, padTop + ph);
        for (let i = 0; i <= 80; i++) {
          const u = i / 80;
          const x = padX + u * pw;
          const y = padTop + ph - sampler.sampleRetention(u) * ph;
          ctx.lineTo(x, y);
        }
        ctx.lineTo(padX + pw, padTop + ph);
        ctx.closePath();
        ctx.fillStyle = "rgba(61, 122, 90, 0.16)";
        ctx.fill();

        ctx.beginPath();
        for (let i = 0; i <= 80; i++) {
          const u = i / 80;
          const x = padX + u * pw;
          const y = padTop + ph - sampler.sampleRetention(u) * ph;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = "#3D7A5A";
        ctx.lineWidth = 2.4;
        ctx.stroke();

        if (psy) {
          const cu = sampler.dropoffCliffU;
          const cx = padX + cu * pw;
          const cy = padTop + ph - sampler.sampleRetention(cu) * ph;
          ctx.fillStyle = "#B83A3A";
          ctx.beginPath();
          ctx.arc(cx, cy, 5, 0, Math.PI * 2);
          ctx.fill();
        }

        const vid = videoRef.current;
        const curT = vid ? vid.currentTime || 0 : 0;
        const u = Math.max(0, Math.min(1, curT / duration));
        const px = padX + u * pw;
        ctx.strokeStyle = "#D97757";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(px, padTop - 4);
        ctx.lineTo(px, padTop + ph + 4);
        ctx.stroke();

        if (tcLabelRef.current) {
          tcLabelRef.current.textContent = `${formatShortSec(curT)} / ${formatShortSec(duration)}`;
        }
      }
      rafId = requestAnimationFrame(draw2d);
    };
    rafId = requestAnimationFrame(draw2d);
    return () => cancelAnimationFrame(rafId);
  }, [effectiveMode, report, sampler, selectedDiagnostic, duration, videoRef, psy]);

  return (
    <>
      {isExpanded && (
        <div
          className="terrain-backdrop"
          onClick={() => setIsExpanded(false)}
          aria-hidden="true"
        />
      )}
      <section
        className={`terrain-dock ${isExpanded ? "terrain-dock-expanded" : ""}`}
        aria-label="Interactive 3D Viewer Retention Landscape"
      >
        <div className="terrain-header">
          <div className="terrain-title-row">
            <strong style={{ color: "var(--ink-primary)", fontSize: "12.5px" }}>
              3D Retention Topography
            </strong>

            {effectiveMode === "3d" && (
              <div className="terrain-control-cluster" role="group" aria-label="Camera Views">
                {(
                  [
                    ["overview", "Overview"],
                    ["cliff", "Cliff Dive"],
                    ["audio", "Audio Rail"],
                    ["top", "Top Map"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className={`terrain-chip ${activePreset === id ? "active" : ""}`}
                    onClick={() => flyToPreset(id)}
                  >
                    <Compass size={10} />
                    {label}
                  </button>
                ))}
              </div>
            )}

            {effectiveMode === "3d" && (
              <div className="terrain-control-cluster" role="group" aria-label="3D Telemetry Layers">
                <button
                  type="button"
                  className={`terrain-layer-btn ${showAudio ? "on" : ""}`}
                  onClick={() => setShowAudio((v) => !v)}
                  title="Toggle 3D Audio Waveform, Beat Cuts & Dead Air"
                >
                  <Activity size={10} />
                  Audio
                </button>
                <button
                  type="button"
                  className={`terrain-layer-btn ${showThreshold ? "on" : ""}`}
                  onClick={() => setShowThreshold((v) => !v)}
                  title="Toggle Algorithmic Target APV Glass Plane"
                >
                  <Target size={10} />
                  Target
                </button>
                <button
                  type="button"
                  className={`terrain-layer-btn ${showStream ? "on" : ""}`}
                  onClick={() => setShowStream((v) => !v)}
                  title="Toggle Flowing Viewer Attention Stream"
                >
                  <Sparkles size={10} />
                  Stream
                </button>
                <button
                  type="button"
                  className={`terrain-layer-btn ${showArcs ? "on" : ""}`}
                  onClick={() => setShowArcs((v) => !v)}
                  title="Toggle Narrative Open-Loop Arcs"
                >
                  <GitBranch size={10} />
                  Arcs
                </button>
              </div>
            )}
          </div>

          <div className="terrain-right-controls">
            {isExpanded && (
              <button
                type="button"
                className="terrain-chip active"
                onClick={togglePlayPause}
                title="Play / Pause Video (Space)"
              >
                {isPlaying ? <Pause size={11} /> : <Play size={11} />}
                {isPlaying ? "Pause" : "Play"}
              </button>
            )}

            <div className="preset-segmented" role="group" aria-label="Timeline View Mode">
              <button
                type="button"
                disabled={webglFailed}
                className={`preset-btn ${effectiveMode === "3d" ? "active" : ""}`}
                onClick={() => setMode("3d")}
                title={
                  webglFailed
                    ? "3D WebGL unavailable on this GPU"
                    : "Interactive 3D Retention Topography"
                }
              >
                <Box size={11} style={{ marginRight: "4px", verticalAlign: "-1px" }} />
                3D
              </button>
              <button
                type="button"
                className={`preset-btn ${effectiveMode === "2d" ? "active" : ""}`}
                onClick={() => setMode("2d")}
                title="Clean 2D Scrub Bar"
              >
                <SlidersHorizontal
                  size={11}
                  style={{ marginRight: "4px", verticalAlign: "-1px" }}
                />
                2D
              </button>
            </div>

            {effectiveMode === "3d" && (
              <button
                type="button"
                className="terrain-expand-btn"
                onClick={() => setIsExpanded((v) => !v)}
                title={isExpanded ? "Collapse 3D Deck (Esc)" : "Expand Full 3D Flight Deck"}
              >
                {isExpanded ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
                {isExpanded ? "Dock" : "Expand"}
              </button>
            )}
          </div>
        </div>

        <div
          ref={hostRef}
          className="terrain-viewport"
          onClick={(e) => {
            if (effectiveMode !== "2d") return;
            const r = e.currentTarget.getBoundingClientRect();
            const u = (e.clientX - r.left - 16) / Math.max(1, r.width - 32);
            seekToFraction(u);
          }}
        >
          {effectiveMode === "2d" && (
            <canvas ref={canvas2dRef} className="terrain-canvas-el" />
          )}

          {/* 2D fallback overlay markers (in 3D mode these live natively as interactive 3D beacons!) */}
          {effectiveMode === "2d" &&
            cutOrders.map((order) => {
              const leftPct = Math.max(3, Math.min(97, (order.start_sec / duration) * 100));
              const isSelected = selectedCutOrderId === order.id;
              return (
                <button
                  key={`cut-pin-${order.id}`}
                  type="button"
                  className={`terrain-ai-marker ${isSelected ? "selected" : ""}`}
                  style={{ left: `${leftPct}%` }}
                  onClick={(e) => {
                    e.stopPropagation();
                    seekToFraction(order.start_sec / duration);
                    onSelectCutOrder?.(order);
                  }}
                  title={`${formatShortSec(order.start_sec)} · [${order.command}] ${order.title}`}
                >
                  <span className="terrain-ai-marker-dot" />
                  <span className="terrain-ai-marker-tc">
                    {formatShortSec(order.start_sec)}
                  </span>
                </button>
              );
            })}

          {effectiveMode === "2d" &&
            criticalThoughts.map((thought, idx) => {
              const leftPct = Math.max(
                3,
                Math.min(97, (thought.timestamp_sec / duration) * 100)
              );
              return (
                <button
                  key={`doom-pin-${idx}-${thought.timestamp_sec}`}
                  type="button"
                  className="terrain-doom-marker"
                  style={{ left: `${leftPct}%` }}
                  onClick={(e) => {
                    e.stopPropagation();
                    seekToFraction(thought.timestamp_sec / duration);
                    onSeekToThought?.(thought.timestamp_sec);
                  }}
                  title={`${formatShortSec(thought.timestamp_sec)} · Critical Swipe Risk: ${thought.thought}`}
                >
                  !
                </button>
              );
            })}

          {/* Live 3D Hover Telemetry HUD */}
          {effectiveMode === "3d" && hoverState && (
            <div
              className="terrain-hover-hud"
              style={{
                left: `${Math.min(Math.max(12, hoverState.x + 14), (hostRef.current?.clientWidth ?? 600) - 236)}px`,
                top: `${Math.max(10, hoverState.y - 92)}px`,
              }}
            >
              <div className="terrain-hover-head">
                <span className="terrain-hover-tc">
                  {formatShortSec(hoverState.insight.sec)}
                </span>
                <span
                  className={`terrain-hover-badge ${
                    hoverState.insight.riskLabel === "Swipe Risk"
                      ? "fail"
                      : hoverState.insight.riskLabel === "Watch Zone"
                        ? "warn"
                        : "pass"
                  }`}
                >
                  {hoverState.insight.retentionPct}% hold · {hoverState.insight.riskLabel}
                </span>
              </div>

              <div className="terrain-hover-grid">
                <span>
                  <Eye size={10} /> Novelty: <b>{hoverState.insight.noveltyLabel}</b>
                </span>
                {hoverState.insight.audioDbfs !== null && (
                  <span>
                    <Layers size={10} /> Audio: <b>{hoverState.insight.audioDbfs} dB</b>
                  </span>
                )}
              </div>

              {hoverState.insight.inDeadAir && (
                <div className="terrain-hover-alert">Dead-air silence gap detected</div>
              )}
              {hoverState.insight.nearbyCutSynced !== null && (
                <div className="terrain-hover-note">
                  Shot cut ·{" "}
                  {hoverState.insight.nearbyCutSynced
                    ? "Beat-synced (clean)"
                    : "Off-beat cut"}
                </div>
              )}
              {(hoverState.beaconLabel ||
                hoverState.insight.activeCutOrderTitle ||
                hoverState.insight.activeIssueTitle) && (
                <div className="terrain-hover-issue">
                  {hoverState.beaconLabel ??
                    hoverState.insight.activeCutOrderTitle ??
                    hoverState.insight.activeIssueTitle}
                </div>
              )}
            </div>
          )}

          <div ref={tcLabelRef} className="terrain-tc-pill">
            0:00.0 / {formatShortSec(duration)}
          </div>

          {effectiveMode === "3d" && (
            <div className="terrain-legend-float">
              <span className="legend-item">
                <span className="legend-dot" style={{ background: "#3D7A5A" }} />
                Hold
              </span>
              <span className="legend-item">
                <span className="legend-dot" style={{ background: "#D97757" }} />
                Target ({Math.round(sampler.requiredApvNorm * 100)}%)
              </span>
              <span className="legend-item">
                <span className="legend-dot" style={{ background: "#B83A3A" }} />
                Cliff ({formatShortSec(sampler.dropoffCliffSec)})
              </span>
            </div>
          )}

          <div className="terrain-hint-pill">
            {effectiveMode === "3d"
              ? "Click to seek · Drag to orbit · Scroll to zoom"
              : "Click anywhere to jump to that moment"}
          </div>
        </div>
      </section>
    </>
  );
};
