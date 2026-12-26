"""Central configuration, hardware guardrails, and CapCut safe-zone constants."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BIN_DIR = PROJECT_ROOT / "bin"
MODELS_DIR = PROJECT_ROOT / "models"
YUNET_MODEL_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"

# Hardware guardrails (Intel Celeron 5205U: 2C/2T, SSE4.2, 3.77 GB RAM)
DEFAULT_THREADS = 2
PHASE1_PEAK_RSS_BUDGET_MB = 400.0
MAX_PROTOTYPE_DURATION_WARN_SEC = 90.0
MAX_PROTOTYPE_DURATION_HARD_SEC = 180.0


def configure_low_ram_threads(num_threads: int = DEFAULT_THREADS) -> None:
    """Pin BLAS/OpenMP/OpenCV thread pools to avoid 2-core context thrashing."""
    t_str = str(max(1, num_threads))
    os.environ["OMP_NUM_THREADS"] = t_str
    os.environ["OPENBLAS_NUM_THREADS"] = t_str
    os.environ["MKL_NUM_THREADS"] = t_str
    try:
        import cv2

        cv2.setNumThreads(max(1, num_threads))
    except Exception:
        pass


@dataclass(frozen=True)
class SafeZoneBox:
    """Normalized [0.0, 1.0] safe-zone rectangle (top-left origin)."""

    x_min: float
    y_min: float
    x_max: float
    y_max: float

    def occluded_fraction(self, bbox: tuple[float, float, float, float]) -> float:
        """Return fraction [0.0, 1.0] of bbox area lying OUTSIDE the safe zone."""
        bx1, by1, bx2, by2 = bbox
        bw = max(0.0, bx2 - bx1)
        bh = max(0.0, by2 - by1)
        area = bw * bh
        if area <= 1e-9:
            return 0.0
        ix1 = max(bx1, self.x_min)
        iy1 = max(by1, self.y_min)
        ix2 = min(bx2, self.x_max)
        iy2 = min(by2, self.y_max)
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
        return max(0.0, min(1.0, 1.0 - (inter / area)))


SAFEZONE_PRESETS: dict[str, SafeZoneBox] = {
    "tiktok": SafeZoneBox(x_min=0.045, y_min=0.095, x_max=0.865, y_max=0.790),
    "reels": SafeZoneBox(x_min=0.045, y_min=0.110, x_max=0.875, y_max=0.780),
    "shorts": SafeZoneBox(x_min=0.045, y_min=0.120, x_max=0.860, y_max=0.765),
    "universal_capcut": SafeZoneBox(x_min=0.045, y_min=0.120, x_max=0.860, y_max=0.765),
}

WATERMARK_KEYWORDS: tuple[str, ...] = (
    "capcut",
    "tiktok",
    "reels",
    "veed",
    "inshot",
)

# Layer 1 stream & audio thresholds
VERTICAL_ASPECT_TARGET = 9.0 / 16.0
VERTICAL_ASPECT_TOLERANCE = 0.02
HDR_PRIMARIES = frozenset({"bt2020", "bt2020nc", "bt2020c"})
HDR_TRANSFERS = frozenset({"arib-std-b67", "smpte2084"})
VFR_FPS_DELTA_THRESHOLD = 0.5
FAKE_60FPS_MIN_FPS = 55.0
FAKE_60FPS_DUP_LUMA_THRESHOLD = 0.6
FAKE_60FPS_DUP_RATIO_THRESHOLD = 0.42
FAKE_4K_MIN_HEIGHT = 3000
MAX_SAFE_BITRATE_MBPS = 32.0
MIN_HD_WIDTH = 1080
MIN_HD_HEIGHT = 1920

LUFS_TOO_QUIET = -17.5
LUFS_OVER_COMPRESSED = -10.5
TRUE_PEAK_CLIP_DBTP = -0.8
VOCAL_SNR_MIN_DB = 3.5

# Layer 1 safe-zone & loop thresholds
SAFEZONE_SAMPLE_FPS = 2.0
SAFEZONE_WORK_W = 360
SAFEZONE_WORK_H = 640
CAPTION_OCCLUSION_THRESHOLD = 0.10
FACE_OCCLUSION_THRESHOLD = 0.20
FACE_OCCLUSION_MIN_DURATION_SEC = 1.5
BLACK_FRAME_LUMA_THRESHOLD = 12.0
ENDSLATE_DARK_LUMA_THRESHOLD = 32.0
FREEZE_DIFF_THRESHOLD = 0.4
FREEZE_MIN_DURATION_SEC = 0.6

# Layer 2 sensory oscilloscope thresholds
SENSORY_SAMPLE_FPS = 10.0
SENSORY_WORK_W = 180
SENSORY_WORK_H = 320
CUT_HSV_STRONG = 0.38
CUT_HSV_COMBO = 0.24
CUT_LUMA_COMBO = 24.0
CUT_REFRACTORY_SEC = 0.20
STATIC_DEAD_ZONE_SEC = 4.5
WHIPLASH_WINDOW_SEC = 3.5
WHIPLASH_MIN_CUTS = 5
INTRO_DEAD_AIR_SEC = 0.30
MID_CLIP_DEAD_AIR_SEC = 0.40
CUT_AUDIO_SYNC_TOLERANCE_SEC = 0.12
SHAKE_ZCR_MIN_HZ = 4.0
SHAKE_MIN_JITTER_PX = 1.35
