import * as THREE from "three";
import type {
  CutOrder,
  DiagnosticEvent,
  DoomscrollerThought,
  FlightReportJSON,
} from "../../types/flight";
import type { TelemetrySampler } from "./telemetrySampler";

export const TERRAIN_W = 14.0;
export const TERRAIN_D = 4.2;
export const MAX_H = 3.1;
export const PLINTH_Y = -0.34;

export interface TerrainUniforms {
  uPlayheadX: { value: number };
  uTime: { value: number };
  uRequiredH: { value: number };
}

export interface InteractiveBeaconMeta {
  kind: "cut_order" | "cliff" | "doom_thought";
  sec: number;
  cutOrder?: CutOrder;
  label: string;
}

export interface BuiltTerrainScene {
  terrainTopMesh: THREE.Mesh;
  terrainUniforms: TerrainUniforms;
  audioGroup: THREE.Group;
  thresholdGroup: THREE.Group;
  arcsGroup: THREE.Group;
  particlesPoints: THREE.Points;
  particlesUniforms: {
    uTime: { value: number };
    uPlayheadU: { value: number };
  };
  beaconsGroup: THREE.Group;
  interactiveMeshes: THREE.Object3D[];
  playheadGroup: THREE.Group;
  playheadOrb: THREE.Mesh;
  playheadRing: THREE.Mesh;
  cliffRing: THREE.Mesh | null;
  disposables: { dispose: () => void }[];
}

function uToX(u: number): number {
  return -TERRAIN_W / 2 + Math.max(0, Math.min(1, u)) * TERRAIN_W;
}

/**
 * Builds the solid, museum-grade architectural plinth, custom GLSL contoured terrain,
 * extruded side skirts, audio/cut glass ribbon, algorithmic threshold plane,
 * narrative open-loop bridges, interactive 3D beacons, and GPU viewer-stream particles.
 */
export function buildTerrainWorld(
  scene: THREE.Scene,
  report: FlightReportJSON,
  sampler: TelemetrySampler,
  selectedDiagnostic: DiagnosticEvent | null,
  cutOrders: CutOrder[],
  selectedCutOrderId: string | null,
  criticalThoughts: DoomscrollerThought[]
): BuiltTerrainScene {
  const disposables: { dispose: () => void }[] = [];
  const interactiveMeshes: THREE.Object3D[] = [];

  // -------------------------------------------------------------------------
  // 1. Architectural Studio Plinth + Precision Scale Ticks
  // -------------------------------------------------------------------------
  const plinthGeo = new THREE.BoxGeometry(TERRAIN_W + 0.9, 0.34, TERRAIN_D + 1.15);
  const plinthMat = new THREE.MeshStandardMaterial({
    color: 0xeae5db,
    roughness: 0.78,
    metalness: 0.04,
  });
  const plinthMesh = new THREE.Mesh(plinthGeo, plinthMat);
  plinthMesh.position.set(0, PLINTH_Y / 2, 0);
  plinthMesh.receiveShadow = true;
  scene.add(plinthMesh);
  disposables.push(plinthGeo, plinthMat);

  // Thin charcoal architectural brass bezel around plinth top edge
  const bezelEdges = new THREE.EdgesGeometry(plinthGeo);
  const bezelMat = new THREE.LineBasicMaterial({
    color: 0xc8c0b2,
    transparent: true,
    opacity: 0.85,
  });
  const bezelLines = new THREE.LineSegments(bezelEdges, bezelMat);
  bezelLines.position.copy(plinthMesh.position);
  scene.add(bezelLines);
  disposables.push(bezelEdges, bezelMat);

  // Subtle shadow-catching studio floor beneath the plinth
  const floorGeo = new THREE.PlaneGeometry(42, 26);
  floorGeo.rotateX(-Math.PI / 2);
  const floorMat = new THREE.ShadowMaterial({ opacity: 0.14 });
  const floorMesh = new THREE.Mesh(floorGeo, floorMat);
  floorMesh.position.y = PLINTH_Y - 0.005;
  floorMesh.receiveShadow = true;
  scene.add(floorMesh);
  disposables.push(floorGeo, floorMat);

  // Subtle architectural grid lines etched onto the plinth top
  const gridGroup = new THREE.Group();
  const gridLineMat = new THREE.LineBasicMaterial({
    color: 0xd3cbbd,
    transparent: true,
    opacity: 0.55,
  });
  disposables.push(gridLineMat);
  const tickCount = Math.min(20, Math.max(6, Math.round(sampler.duration)));
  const gridPts: number[] = [];
  for (let i = 0; i <= tickCount; i++) {
    const x = uToX(i / tickCount);
    gridPts.push(x, 0.004, -TERRAIN_D / 2 - 0.45, x, 0.004, TERRAIN_D / 2 + 0.45);
  }
  const gridGeo = new THREE.BufferGeometry();
  gridGeo.setAttribute("position", new THREE.Float32BufferAttribute(gridPts, 3));
  gridGroup.add(new THREE.LineSegments(gridGeo, gridLineMat));
  scene.add(gridGroup);
  disposables.push(gridGeo);

  // -------------------------------------------------------------------------
  // 2. Solid Sculpted 3D Retention Terrain with Custom GLSL Topographic Shaders
  // -------------------------------------------------------------------------
  const segX = Math.max(96, Math.min(180, Math.round(sampler.duration * 6)));
  const segZ = 28;
  const topGeo = new THREE.PlaneGeometry(TERRAIN_W, TERRAIN_D, segX, segZ);
  topGeo.rotateX(-Math.PI / 2);

  const posAttr = topGeo.attributes.position;
  const colors = new Float32Array(posAttr.count * 3);

  const cSageDeep = new THREE.Color("#2E6B4E");
  const cSage = new THREE.Color("#458565");
  const cAmber = new THREE.Color("#DDA14B");
  const cTerracotta = new THREE.Color("#D97757");
  const cBrick = new THREE.Color("#B83A3A");
  const tmpCol = new THREE.Color();

  for (let i = 0; i < posAttr.count; i++) {
    const vx = posAttr.getX(i);
    const vz = posAttr.getZ(i);
    const u = (vx + TERRAIN_W / 2) / TERRAIN_W;
    const zNorm = vz / (TERRAIN_D * 0.5);

    const elev = sampler.elevationAt(u, zNorm, MAX_H);
    posAttr.setY(i, elev);

    const ret = sampler.sampleRetention(u);
    const risk = sampler.sampleRisk(u);

    if (risk >= 0.52 || ret < 0.42) {
      const t = Math.min(1, Math.max(0, (risk - 0.42) * 1.9));
      tmpCol.copy(cTerracotta).lerp(cBrick, t);
    } else if (risk >= 0.28 || ret < 0.7) {
      const t = Math.min(1, Math.max(0, (risk - 0.24) * 2.4));
      tmpCol.copy(cAmber).lerp(cTerracotta, t);
    } else {
      const t = Math.min(1, Math.max(0, risk * 2.2));
      tmpCol.copy(cSageDeep).lerp(cSage, 0.55).lerp(cAmber, t * 0.72);
    }

    // Subtle elevation-based luminance lift on ridge crests
    const crestLift = Math.max(0, (elev / MAX_H - 0.5) * 0.14);
    tmpCol.offsetHSL(0, 0.02, crestLift);

    colors[i * 3] = tmpCol.r;
    colors[i * 3 + 1] = tmpCol.g;
    colors[i * 3 + 2] = tmpCol.b;
  }
  topGeo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  topGeo.computeVertexNormals();

  const terrainUniforms: TerrainUniforms = {
    uPlayheadX: { value: -TERRAIN_W / 2 },
    uTime: { value: 0 },
    uRequiredH: { value: sampler.requiredApvNorm * MAX_H },
  };

  const terrainMat = new THREE.MeshPhysicalMaterial({
    vertexColors: true,
    roughness: 0.42,
    metalness: 0.06,
    clearcoat: 0.28,
    clearcoatRoughness: 0.38,
    side: THREE.FrontSide,
  });

  // Inject crisp GLSL anti-aliased topographic contour lines + live playhead scanline!
  terrainMat.onBeforeCompile = (shader) => {
    shader.uniforms.uPlayheadX = terrainUniforms.uPlayheadX;
    shader.uniforms.uTime = terrainUniforms.uTime;
    shader.uniforms.uRequiredH = terrainUniforms.uRequiredH;

    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        `#include <common>
        varying vec3 vTopoWorldPos;`
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
        vTopoWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;`
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        uniform float uPlayheadX;
        uniform float uTime;
        uniform float uRequiredH;
        varying vec3 vTopoWorldPos;`
      )
      .replace(
        "#include <dithering_fragment>",
        `
        // Anti-aliased topographic elevation contour lines every 0.34 units
        float contourFreq = 3.1;
        float hCoord = vTopoWorldPos.y * contourFreq;
        float hDist = abs(fract(hCoord - 0.5) - 0.5) / max(0.0005, fwidth(hCoord));
        float contourMask = 1.0 - smoothstep(0.0, 1.35, hDist);

        // Subtle warm charcoal contour ink
        vec3 inkCol = vec3(0.11, 0.11, 0.10);
        gl_FragColor.rgb = mix(gl_FragColor.rgb, inkCol, contourMask * 0.24);

        // Glowing terracotta threshold contour right at required APV altitude
        float reqDist = abs(vTopoWorldPos.y - uRequiredH) / max(0.002, fwidth(vTopoWorldPos.y) * 1.8);
        float reqMask = 1.0 - smoothstep(0.0, 1.9, reqDist);
        gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(0.95, 0.55, 0.36), reqMask * 0.55);

        // Live luminous playhead laser sweep across the 3D terrain ridge
        float playDist = abs(vTopoWorldPos.x - uPlayheadX);
        float playGlow = exp(-playDist * 14.0);
        float playCore = exp(-playDist * 65.0);
        gl_FragColor.rgb += vec3(0.85, 0.44, 0.30) * (playGlow * 0.22 + playCore * 0.45);

        #include <dithering_fragment>
        `
      );
  };

  const terrainTopMesh = new THREE.Mesh(topGeo, terrainMat);
  terrainTopMesh.castShadow = true;
  terrainTopMesh.receiveShadow = true;
  scene.add(terrainTopMesh);
  disposables.push(topGeo, terrainMat);

  // Solid architectural skirt walls so the terrain reads as a milled solid 3D relief block!
  const skirtMat = new THREE.MeshStandardMaterial({
    color: 0xd9d2c5,
    roughness: 0.72,
    metalness: 0.04,
    side: THREE.DoubleSide,
  });
  disposables.push(skirtMat);

  const buildSkirtWall = (
    sampleCount: number,
    pointAt: (i: number) => [number, number, number]
  ) => {
    const verts: number[] = [];
    const indices: number[] = [];
    for (let i = 0; i <= sampleCount; i++) {
      const [x, y, z] = pointAt(i);
      verts.push(x, y, z);
      verts.push(x, 0.0, z);
      if (i < sampleCount) {
        const a = i * 2;
        const b = a + 1;
        const c = a + 2;
        const d = a + 3;
        indices.push(a, b, c, c, b, d);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
    g.setIndex(indices);
    g.computeVertexNormals();
    const mesh = new THREE.Mesh(g, skirtMat);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    scene.add(mesh);
    disposables.push(g);
  };

  // Front skirt (z = +TERRAIN_D/2) & Back skirt (z = -TERRAIN_D/2)
  buildSkirtWall(segX, (i) => {
    const u = i / segX;
    return [uToX(u), sampler.elevationAt(u, 1, MAX_H), TERRAIN_D / 2];
  });
  buildSkirtWall(segX, (i) => {
    const u = i / segX;
    return [uToX(u), sampler.elevationAt(u, -1, MAX_H), -TERRAIN_D / 2];
  });
  // Left cap (u = 0) & Right cap (u = 1)
  buildSkirtWall(segZ, (i) => {
    const zNorm = -1 + (i / segZ) * 2;
    return [-TERRAIN_W / 2, sampler.elevationAt(0, zNorm, MAX_H), zNorm * (TERRAIN_D / 2)];
  });
  buildSkirtWall(segZ, (i) => {
    const zNorm = -1 + (i / segZ) * 2;
    return [TERRAIN_W / 2, sampler.elevationAt(1, zNorm, MAX_H), zNorm * (TERRAIN_D / 2)];
  });

  // Crisp glowing ridge crest spine line along z = 0
  const spinePts: THREE.Vector3[] = [];
  for (let i = 0; i <= 110; i++) {
    const u = i / 110;
    spinePts.push(new THREE.Vector3(uToX(u), sampler.elevationAt(u, 0, MAX_H) + 0.03, 0));
  }
  const spineCurve = new THREE.CatmullRomCurve3(spinePts);
  const spineTubeGeo = new THREE.TubeGeometry(spineCurve, 120, 0.022, 6, false);
  const spineTubeMat = new THREE.MeshBasicMaterial({
    color: 0xfaf9f5,
    transparent: true,
    opacity: 0.72,
  });
  scene.add(new THREE.Mesh(spineTubeGeo, spineTubeMat));
  disposables.push(spineTubeGeo, spineTubeMat);

  // -------------------------------------------------------------------------
  // 3. Layer B: 3D Sculpted Audio Waveform Ribbon + Beat Cut Gates + Dead Air
  // -------------------------------------------------------------------------
  const audioGroup = new THREE.Group();
  const audioZ = TERRAIN_D / 2 + 0.32;
  const barCount = Math.min(96, Math.max(36, Math.round(sampler.duration * 3.5)));
  const barW = (TERRAIN_W / barCount) * 0.62;
  const barGeo = new THREE.BoxGeometry(barW, 1, 0.11);
  const barMat = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    roughness: 0.35,
    metalness: 0.18,
    transparent: true,
    opacity: 0.88,
  });
  const audioBars = new THREE.InstancedMesh(barGeo, barMat, barCount);
  const dummy = new THREE.Object3D();
  const cAudioWarm = new THREE.Color("#C78A52");
  const cAudioPeak = new THREE.Color("#D97757");
  const cAudioQuiet = new THREE.Color("#B8B0A2");
  const barCol = new THREE.Color();

  for (let i = 0; i < barCount; i++) {
    const u = (i + 0.5) / barCount;
    const energy = sampler.sampleAudioEnergy(u);
    const h = Math.max(0.06, energy * 0.95);
    dummy.position.set(uToX(u), h / 2, audioZ);
    dummy.scale.set(1, h, 1);
    dummy.updateMatrix();
    audioBars.setMatrixAt(i, dummy.matrix);

    if (energy < 0.16) {
      barCol.copy(cAudioQuiet);
    } else if (energy > 0.72) {
      barCol.copy(cAudioPeak);
    } else {
      barCol.copy(cAudioWarm);
    }
    audioBars.setColorAt(i, barCol);
  }
  audioBars.instanceMatrix.needsUpdate = true;
  if (audioBars.instanceColor) audioBars.instanceColor.needsUpdate = true;
  audioGroup.add(audioBars);
  disposables.push(barGeo, barMat);

  // Beat Cut Gates (vertical architectural ticks along the front audio rail)
  const cutSyncedMat = new THREE.MeshBasicMaterial({ color: 0x3d7a5a });
  const cutOffbeatMat = new THREE.MeshBasicMaterial({ color: 0xd97757 });
  const cutGeo = new THREE.BoxGeometry(0.032, 0.55, 0.24);
  disposables.push(cutSyncedMat, cutOffbeatMat, cutGeo);

  for (const cut of (report.layer2_sensory?.shot_cuts ?? []).slice(0, 48)) {
    const u = cut.time_sec / sampler.duration;
    const m = new THREE.Mesh(cutGeo, cut.audio_synced ? cutSyncedMat : cutOffbeatMat);
    m.position.set(uToX(u), 0.275, audioZ + 0.12);
    audioGroup.add(m);
  }

  // Dead-Air Void Troughs (subtle crimson warning strips along the front edge)
  const deadAirMat = new THREE.MeshBasicMaterial({
    color: 0xb83a3a,
    transparent: true,
    opacity: 0.42,
  });
  disposables.push(deadAirMat);
  for (const span of report.layer2_sensory?.dead_air_spans ?? []) {
    const u0 = Math.max(0, Math.min(1, span.start_sec / sampler.duration));
    const u1 = Math.max(u0 + 0.012, Math.min(1, span.end_sec / sampler.duration));
    const w = Math.max(0.12, (u1 - u0) * TERRAIN_W);
    const g = new THREE.BoxGeometry(w, 0.05, 0.36);
    const mesh = new THREE.Mesh(g, deadAirMat);
    mesh.position.set(uToX((u0 + u1) / 2), 0.025, audioZ);
    audioGroup.add(mesh);
    disposables.push(g);
  }
  scene.add(audioGroup);

  // -------------------------------------------------------------------------
  // 4. Layer C: Frosted Algorithmic Expansion Threshold Glass Plane
  // -------------------------------------------------------------------------
  const thresholdGroup = new THREE.Group();
  const reqY = sampler.requiredApvNorm * MAX_H;
  const glassGeo = new THREE.PlaneGeometry(TERRAIN_W + 0.35, TERRAIN_D + 0.35);
  glassGeo.rotateX(-Math.PI / 2);
  const glassMat = new THREE.MeshPhysicalMaterial({
    color: 0xd97757,
    transparent: true,
    opacity: 0.08,
    roughness: 0.15,
    metalness: 0.05,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const glassMesh = new THREE.Mesh(glassGeo, glassMat);
  glassMesh.position.y = reqY;
  thresholdGroup.add(glassMesh);

  // Crisp glowing rim around the threshold plane
  const rimPts = [
    new THREE.Vector3(-TERRAIN_W / 2 - 0.175, reqY, -TERRAIN_D / 2 - 0.175),
    new THREE.Vector3(TERRAIN_W / 2 + 0.175, reqY, -TERRAIN_D / 2 - 0.175),
    new THREE.Vector3(TERRAIN_W / 2 + 0.175, reqY, TERRAIN_D / 2 + 0.175),
    new THREE.Vector3(-TERRAIN_W / 2 - 0.175, reqY, TERRAIN_D / 2 + 0.175),
    new THREE.Vector3(-TERRAIN_W / 2 - 0.175, reqY, -TERRAIN_D / 2 - 0.175),
  ];
  const rimGeo = new THREE.BufferGeometry().setFromPoints(rimPts);
  const rimMat = new THREE.LineBasicMaterial({
    color: 0xd97757,
    transparent: true,
    opacity: 0.62,
  });
  thresholdGroup.add(new THREE.Line(rimGeo, rimMat));
  scene.add(thresholdGroup);
  disposables.push(glassGeo, glassMat, rimGeo, rimMat);

  // -------------------------------------------------------------------------
  // 5. Layer D: Narrative Open-Loop Suspended Arcs & Pivot Pillars
  // -------------------------------------------------------------------------
  const arcsGroup = new THREE.Group();
  const arcResolvedMat = new THREE.MeshStandardMaterial({
    color: 0x3d7a5a,
    emissive: 0x26543c,
    emissiveIntensity: 0.35,
    roughness: 0.3,
    metalness: 0.25,
    transparent: true,
    opacity: 0.85,
  });
  const arcOpenMat = new THREE.MeshStandardMaterial({
    color: 0xd69e4e,
    emissive: 0x8f6221,
    emissiveIntensity: 0.35,
    roughness: 0.3,
    metalness: 0.25,
    transparent: true,
    opacity: 0.82,
  });
  disposables.push(arcResolvedMat, arcOpenMat);

  const openLoops = report.layer3_cognitive?.narrative?.open_loops ?? [];
  for (let i = 0; i < Math.min(6, openLoops.length); i++) {
    const loop = openLoops[i];
    const u0 = Math.max(0, Math.min(0.95, loop.opened_at_sec / sampler.duration));
    const resolved = loop.resolved_at_sec !== null;
    const u1 = resolved
      ? Math.max(u0 + 0.05, Math.min(1, (loop.resolved_at_sec ?? sampler.duration) / sampler.duration))
      : Math.min(1, u0 + 0.28);

    const x0 = uToX(u0);
    const x1 = uToX(u1);
    const y0 = sampler.elevationAt(u0, -0.35, MAX_H) + 0.06;
    const y1 = sampler.elevationAt(u1, -0.35, MAX_H) + 0.06;
    const zOffset = -0.55 - (i % 2) * 0.45;
    const peakY = Math.max(y0, y1) + 0.85 + Math.abs(x1 - x0) * 0.14;

    const arcCurve = new THREE.QuadraticBezierCurve3(
      new THREE.Vector3(x0, y0, zOffset),
      new THREE.Vector3((x0 + x1) * 0.5, peakY, zOffset),
      new THREE.Vector3(x1, y1, zOffset)
    );
    const arcGeo = new THREE.TubeGeometry(arcCurve, 36, 0.026, 8, false);
    arcsGroup.add(new THREE.Mesh(arcGeo, resolved ? arcResolvedMat : arcOpenMat));
    disposables.push(arcGeo);
  }

  // Narrative Pivot Diamonds
  const pivotGeo = new THREE.OctahedronGeometry(0.11, 0);
  const pivotMat = new THREE.MeshStandardMaterial({
    color: 0x3d7a5a,
    emissive: 0x1c4530,
    emissiveIntensity: 0.3,
    roughness: 0.25,
    metalness: 0.3,
  });
  disposables.push(pivotGeo, pivotMat);
  for (const pivSec of (report.layer3_cognitive?.narrative?.pivot_timestamps ?? []).slice(0, 8)) {
    const u = Math.max(0, Math.min(1, pivSec / sampler.duration));
    const px = uToX(u);
    const py = sampler.elevationAt(u, 0, MAX_H);
    const gem = new THREE.Mesh(pivotGeo, pivotMat);
    gem.position.set(px, py + 0.28, 0);
    arcsGroup.add(gem);
  }
  scene.add(arcsGroup);

  // -------------------------------------------------------------------------
  // 6. Layer E: GPU-Animated Flowing Viewer Retention Particle Stream
  // -------------------------------------------------------------------------
  const PARTICLE_COUNT = 380;
  const pStarts = new Float32Array(PARTICLE_COUNT);
  const pSpeeds = new Float32Array(PARTICLE_COUNT);
  const pZNorm = new Float32Array(PARTICLE_COUNT);
  const pHeights = new Float32Array(PARTICLE_COUNT);
  const pDummyPos = new Float32Array(PARTICLE_COUNT * 3);

  // Bake a 128-sample lookup table of ridge height & hazard into uniforms for zero-CPU GPU flow!
  const LUT_SIZE = 64;
  const lutElev = new Float32Array(LUT_SIZE);
  const lutRisk = new Float32Array(LUT_SIZE);
  for (let i = 0; i < LUT_SIZE; i++) {
    const u = i / (LUT_SIZE - 1);
    lutElev[i] = sampler.elevationAt(u, 0, MAX_H);
    lutRisk[i] = sampler.sampleRisk(u);
  }

  for (let i = 0; i < PARTICLE_COUNT; i++) {
    pStarts[i] = (i / PARTICLE_COUNT) + Math.sin(i * 12.9898) * 0.01;
    pSpeeds[i] = 0.055 + ((i * 73) % 100) / 2200;
    pZNorm[i] = (((i * 37) % 100) / 100 - 0.5) * 1.45;
    pHeights[i] = 0.14 + ((i * 19) % 100) / 380;
  }

  const pGeo = new THREE.BufferGeometry();
  pGeo.setAttribute("position", new THREE.BufferAttribute(pDummyPos, 3));
  pGeo.setAttribute("aStart", new THREE.BufferAttribute(pStarts, 1));
  pGeo.setAttribute("aSpeed", new THREE.BufferAttribute(pSpeeds, 1));
  pGeo.setAttribute("aZNorm", new THREE.BufferAttribute(pZNorm, 1));
  pGeo.setAttribute("aHover", new THREE.BufferAttribute(pHeights, 1));

  const particlesUniforms = {
    uTime: { value: 0 },
    uPlayheadU: { value: 0 },
  };

  const pMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.NormalBlending,
    uniforms: {
      uTime: particlesUniforms.uTime,
      uTerrainW: { value: TERRAIN_W },
      uTerrainD: { value: TERRAIN_D },
      uLutElev: { value: lutElev },
      uLutRisk: { value: lutRisk },
    },
    vertexShader: `
      attribute float aStart;
      attribute float aSpeed;
      attribute float aZNorm;
      attribute float aHover;

      uniform float uTime;
      uniform float uTerrainW;
      uniform float uTerrainD;
      uniform float uLutElev[64];
      uniform float uLutRisk[64];

      varying float vRisk;
      varying float vAlpha;

      void main() {
        float u = fract(aStart + uTime * aSpeed);
        float fIdx = u * 63.0;
        int i0 = int(floor(fIdx));
        int i1 = min(63, i0 + 1);
        float frac = fIdx - float(i0);

        float elev = mix(uLutElev[i0], uLutElev[i1], frac);
        float risk = mix(uLutRisk[i0], uLutRisk[i1], frac);

        float x = -uTerrainW * 0.5 + u * uTerrainW;
        // High-risk moments peel viewers outward & slightly downward like swiping off the ridge
        float peel = smoothstep(0.45, 0.88, risk);
        float z = aZNorm * (uTerrainD * 0.34) + peel * sign(aZNorm + 0.001) * 0.55;
        float y = elev + aHover + sin(uTime * 2.4 + aStart * 24.0) * 0.045 - peel * 0.25;

        vRisk = risk;
        float edgeFade = smoothstep(0.0, 0.06, u) * (1.0 - smoothstep(0.92, 1.0, u));
        vAlpha = edgeFade * (0.78 - peel * 0.25);

        vec4 mvPosition = modelViewMatrix * vec4(x, y, z, 1.0);
        gl_PointSize = clamp((38.0 / -mvPosition.z), 2.5, 8.5);
        gl_Position = projectionMatrix * mvPosition;
      }
    `,
    fragmentShader: `
      varying float vRisk;
      varying float vAlpha;
      void main() {
        float d = length(gl_PointCoord - vec2(0.5));
        if (d > 0.5) discard;
        float soft = smoothstep(0.5, 0.12, d);
        vec3 colSafe = vec3(0.24, 0.52, 0.38);
        vec3 colRisk = vec3(0.85, 0.43, 0.29);
        vec3 col = mix(colSafe, colRisk, smoothstep(0.25, 0.72, vRisk));
        gl_FragColor = vec4(col, soft * vAlpha);
      }
    `,
  });

  const particlesPoints = new THREE.Points(pGeo, pMat);
  particlesPoints.frustumCulled = false;
  scene.add(particlesPoints);
  disposables.push(pGeo, pMat);

  // -------------------------------------------------------------------------
  // 7. Interactive 3D Beacons (Drop-Off Cliff, AI Cut Orders, Swipe Risks)
  // -------------------------------------------------------------------------
  const beaconsGroup = new THREE.Group();
  let cliffRing: THREE.Mesh | null = null;

  // Drop-Off Cliff Beacon (tall architectural crimson spire + pulsing ring)
  if (report.layer4_psychophysics) {
    const cx = uToX(sampler.dropoffCliffU);
    const cy = sampler.elevationAt(sampler.dropoffCliffU, 0, MAX_H);

    const stemGeo = new THREE.CylinderGeometry(0.018, 0.018, 0.82, 8);
    const stemMat = new THREE.MeshStandardMaterial({
      color: 0xb83a3a,
      roughness: 0.3,
      metalness: 0.4,
    });
    const stem = new THREE.Mesh(stemGeo, stemMat);
    stem.position.set(cx, cy + 0.41, 0);
    beaconsGroup.add(stem);

    const headGeo = new THREE.OctahedronGeometry(0.16, 0);
    const headMat = new THREE.MeshStandardMaterial({
      color: 0xb83a3a,
      emissive: 0x7c1d1d,
      emissiveIntensity: 0.45,
      roughness: 0.22,
      metalness: 0.25,
    });
    const head = new THREE.Mesh(headGeo, headMat);
    head.position.set(cx, cy + 0.88, 0);
    head.userData.beacon = {
      kind: "cliff",
      sec: sampler.dropoffCliffSec,
      label: `Drop-Off Cliff (-${Math.round(sampler.dropoffCliffDropPct)}%)`,
    } satisfies InteractiveBeaconMeta;
    beaconsGroup.add(head);
    interactiveMeshes.push(head);

    const ringGeo = new THREE.RingGeometry(0.16, 0.23, 24);
    ringGeo.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xb83a3a,
      transparent: true,
      opacity: 0.65,
      side: THREE.DoubleSide,
    });
    cliffRing = new THREE.Mesh(ringGeo, ringMat);
    cliffRing.position.set(cx, cy + 0.06, 0);
    beaconsGroup.add(cliffRing);
    disposables.push(stemGeo, stemMat, headGeo, headMat, ringGeo, ringMat);
  }

  // AI Council Cut Order Beacons (floating terracotta/amber pins with selection highlight)
  const orderStemGeo = new THREE.CylinderGeometry(0.015, 0.015, 0.62, 8);
  const orderHeadGeo = new THREE.SphereGeometry(0.13, 14, 14);
  disposables.push(orderStemGeo, orderHeadGeo);

  for (const order of cutOrders) {
    const u = Math.max(0, Math.min(1, order.start_sec / sampler.duration));
    const ox = uToX(u);
    const oy = sampler.elevationAt(u, 0.35, MAX_H);
    const isSel = selectedCutOrderId === order.id;

    const col =
      order.priority === "P0_BLOCKER"
        ? 0xb83a3a
        : isSel
          ? 0xd97757
          : 0x191918;

    const mMat = new THREE.MeshStandardMaterial({
      color: col,
      emissive: isSel ? 0xd97757 : 0x000000,
      emissiveIntensity: isSel ? 0.45 : 0,
      roughness: 0.28,
      metalness: 0.35,
    });
    disposables.push(mMat);

    const stem = new THREE.Mesh(orderStemGeo, mMat);
    stem.position.set(ox, oy + 0.31, 0.52);
    beaconsGroup.add(stem);

    const head = new THREE.Mesh(orderHeadGeo, mMat);
    head.position.set(ox, oy + 0.66, 0.52);
    head.scale.setScalar(isSel ? 1.3 : 1.0);
    head.userData.beacon = {
      kind: "cut_order",
      sec: order.start_sec,
      cutOrder: order,
      label: `[${order.command}] ${order.title}`,
    } satisfies InteractiveBeaconMeta;
    beaconsGroup.add(head);
    interactiveMeshes.push(head);
  }

  // Critical Doomscroller Swipe-Risk Spikes
  const doomGeo = new THREE.ConeGeometry(0.11, 0.3, 6);
  const doomMat = new THREE.MeshStandardMaterial({
    color: 0xd97757,
    emissive: 0x8c3c22,
    emissiveIntensity: 0.35,
    roughness: 0.3,
  });
  disposables.push(doomGeo, doomMat);

  for (const thought of criticalThoughts) {
    const u = Math.max(0, Math.min(1, thought.timestamp_sec / sampler.duration));
    const tx = uToX(u);
    const ty = sampler.elevationAt(u, -0.45, MAX_H);
    const cone = new THREE.Mesh(doomGeo, doomMat);
    cone.rotation.x = Math.PI; // Points sharply down at the danger spot
    cone.position.set(tx, ty + 0.48, -0.78);
    cone.userData.beacon = {
      kind: "doom_thought",
      sec: thought.timestamp_sec,
      label: `Swipe Risk: ${thought.thought}`,
    } satisfies InteractiveBeaconMeta;
    beaconsGroup.add(cone);
    interactiveMeshes.push(cone);
  }

  // Selected Diagnostic Volumetric Curtain
  if (selectedDiagnostic) {
    const u0 = Math.max(0, Math.min(1, selectedDiagnostic.start_sec / sampler.duration));
    const u1 = Math.max(u0 + 0.025, Math.min(1, selectedDiagnostic.end_sec / sampler.duration));
    const sw = Math.max(0.28, (u1 - u0) * TERRAIN_W);
    const cx = uToX((u0 + u1) * 0.5);

    const boxGeo = new THREE.BoxGeometry(sw, MAX_H + 0.9, TERRAIN_D + 0.2);
    const boxMat = new THREE.MeshPhysicalMaterial({
      color: 0xd97757,
      transparent: true,
      opacity: 0.14,
      roughness: 0.2,
      depthWrite: false,
    });
    const curtain = new THREE.Mesh(boxGeo, boxMat);
    curtain.position.set(cx, (MAX_H + 0.9) * 0.5, 0);
    beaconsGroup.add(curtain);

    const edgeGeo = new THREE.EdgesGeometry(boxGeo);
    const edgeMat = new THREE.LineBasicMaterial({
      color: 0xd97757,
      transparent: true,
      opacity: 0.55,
    });
    const edgeLines = new THREE.LineSegments(edgeGeo, edgeMat);
    edgeLines.position.copy(curtain.position);
    beaconsGroup.add(edgeLines);
    disposables.push(boxGeo, boxMat, edgeGeo, edgeMat);
  }

  scene.add(beaconsGroup);

  // -------------------------------------------------------------------------
  // 8. Architectural Terracotta Playhead Scanner Blade + Elevation Halo Ring
  // -------------------------------------------------------------------------
  const playheadGroup = new THREE.Group();
  const bladeGeo = new THREE.PlaneGeometry(TERRAIN_D + 0.7, MAX_H + 1.05);
  bladeGeo.rotateY(Math.PI / 2);
  const bladeMat = new THREE.MeshBasicMaterial({
    color: 0xd97757,
    transparent: true,
    opacity: 0.14,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const bladeMesh = new THREE.Mesh(bladeGeo, bladeMat);
  bladeMesh.position.set(0, (MAX_H + 1.05) * 0.5, 0);
  playheadGroup.add(bladeMesh);

  // Crisp vertical metallic needle at the front edge
  const needleGeo = new THREE.CylinderGeometry(0.018, 0.018, MAX_H + 1.05, 8);
  const needleMat = new THREE.MeshStandardMaterial({
    color: 0xd97757,
    emissive: 0xa1492c,
    emissiveIntensity: 0.4,
    roughness: 0.25,
    metalness: 0.5,
  });
  const frontNeedle = new THREE.Mesh(needleGeo, needleMat);
  frontNeedle.position.set(0, (MAX_H + 1.05) * 0.5, TERRAIN_D / 2 + 0.35);
  playheadGroup.add(frontNeedle);

  const orbGeo = new THREE.SphereGeometry(0.11, 16, 16);
  const orbMat = new THREE.MeshStandardMaterial({
    color: 0xd97757,
    emissive: 0xd97757,
    emissiveIntensity: 0.55,
    roughness: 0.2,
    metalness: 0.25,
  });
  const playheadOrb = new THREE.Mesh(orbGeo, orbMat);
  playheadOrb.position.set(0, MAX_H + 0.12, 0);
  playheadGroup.add(playheadOrb);

  const ringGeo = new THREE.RingGeometry(0.14, 0.2, 24);
  ringGeo.rotateX(-Math.PI / 2);
  const ringMat = new THREE.MeshBasicMaterial({
    color: 0xd97757,
    transparent: true,
    opacity: 0.8,
    side: THREE.DoubleSide,
  });
  const playheadRing = new THREE.Mesh(ringGeo, ringMat);
  playheadRing.position.set(0, MAX_H + 0.08, 0);
  playheadGroup.add(playheadRing);

  playheadGroup.position.x = -TERRAIN_W / 2;
  scene.add(playheadGroup);
  disposables.push(bladeGeo, bladeMat, needleGeo, needleMat, orbGeo, orbMat, ringGeo, ringMat);

  return {
    terrainTopMesh,
    terrainUniforms,
    audioGroup,
    thresholdGroup,
    arcsGroup,
    particlesPoints,
    particlesUniforms,
    beaconsGroup,
    interactiveMeshes,
    playheadGroup,
    playheadOrb,
    playheadRing,
    cliffRing,
    disposables,
  };
}
