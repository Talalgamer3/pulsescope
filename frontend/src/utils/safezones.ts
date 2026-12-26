import type { BoundingBoxNorm, PlatformPreset } from "../types/flight";

export interface SafeZoneBox {
  label: string;
  shortLabel: string;
  xMin: number;
  yMin: number;
  xMax: number;
  yMax: number;
}

/** Exact normalized coordinates mirrored from `src/pulsescope/config.py` */
export const SAFEZONE_PRESETS: Record<PlatformPreset, SafeZoneBox> = {
  universal_capcut: {
    label: "Universal CapCut",
    shortLabel: "Universal",
    xMin: 0.045,
    yMin: 0.12,
    xMax: 0.86,
    yMax: 0.765,
  },
  tiktok: {
    label: "TikTok",
    shortLabel: "TikTok",
    xMin: 0.045,
    yMin: 0.095,
    xMax: 0.865,
    yMax: 0.79,
  },
  reels: {
    label: "Instagram Reels",
    shortLabel: "Reels",
    xMin: 0.045,
    yMin: 0.11,
    xMax: 0.875,
    yMax: 0.78,
  },
  shorts: {
    label: "YouTube Shorts",
    shortLabel: "Shorts",
    xMin: 0.045,
    yMin: 0.12,
    xMax: 0.86,
    yMax: 0.765,
  },
};

export const PRESET_ORDER: PlatformPreset[] = [
  "universal_capcut",
  "tiktok",
  "reels",
  "shorts",
];

/** Compute fraction [0, 1] of a normalized bbox lying OUTSIDE the active safe box. */
export function occludedFraction(bbox: BoundingBoxNorm, zone: SafeZoneBox): number {
  const [bx1, by1, bx2, by2] = bbox;
  const bw = Math.max(0, bx2 - bx1);
  const bh = Math.max(0, by2 - by1);
  const area = bw * bh;
  if (area <= 1e-9) return 0;

  const ix1 = Math.max(bx1, zone.xMin);
  const iy1 = Math.max(by1, zone.yMin);
  const ix2 = Math.min(bx2, zone.xMax);
  const iy2 = Math.min(by2, zone.yMax);
  const inter = Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
  return Math.max(0, Math.min(1, 1 - inter / area));
}
