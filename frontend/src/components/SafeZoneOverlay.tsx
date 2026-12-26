import React from "react";
import type { OCRFrameObservation, PlatformPreset } from "../types/flight";
import { occludedFraction, SAFEZONE_PRESETS } from "../utils/safezones";

interface SafeZoneOverlayProps {
  preset: PlatformPreset;
  showChrome: boolean;
  showSafeGuide?: boolean;
  ocrTimeline: OCRFrameObservation[];
  quantizedTimeSec: number;
  progressFrac?: number;
}

const W = 1080;
const H = 1920;

const FONT_UI = "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', Roboto, sans-serif";

/** Shared authentic iOS Status Bar + Dynamic Island (1080x1920 coordinate space) */
const IOSStatusBar: React.FC = () => (
  <g>
    {/* Subtle top readability scrim */}
    <rect x={0} y={0} width={W} height={240} fill="url(#topScrimGrad)" />
    {/* Dynamic Island */}
    <rect x={392} y={24} width={296} height={74} rx={37} fill="#080808" />
    <circle cx={632} cy={61} r={14} fill="#141824" />
    <circle cx={632} cy={61} r={6} fill="#1f2d4d" />
    {/* Time 9:41 */}
    <text
      x={116}
      y={76}
      fill="#FFFFFF"
      fontSize={38}
      fontWeight={700}
      fontFamily={FONT_UI}
      textAnchor="middle"
    >
      9:41
    </text>
    {/* Signal bars + 5G + Battery */}
    <g transform="translate(815, 44)" fill="#FFFFFF">
      <rect x={0} y={22} width={8} height={12} rx={2} />
      <rect x={12} y={16} width={8} height={18} rx={2} />
      <rect x={24} y={9} width={8} height={25} rx={2} />
      <rect x={36} y={2} width={8} height={32} rx={2} />
      <text x={58} y={31} fontSize={28} fontWeight={700} fontFamily={FONT_UI}>
        5G
      </text>
      {/* Battery */}
      <rect
        x={116}
        y={4}
        width={64}
        height={30}
        rx={8}
        fill="none"
        stroke="#FFFFFF"
        strokeWidth={3.5}
        opacity={0.9}
      />
      <rect x={122} y={10} width={48} height={18} rx={4} fill="#FFFFFF" />
      <rect x={183} y={13} width={6} height={12} rx={2} fill="#FFFFFF" opacity={0.75} />
    </g>
  </g>
);

/** Shared iOS Home Indicator */
const HomeIndicator: React.FC = () => (
  <rect x={345} y={H - 28} width={390} height={11} rx={6} fill="rgba(255,255,255,0.88)" />
);

/** 1. Authentic TikTok Native iOS UI Overlay */
const TikTokUI: React.FC<{ progressFrac: number }> = ({ progressFrac }) => (
  <g filter="url(#uiTextShadow)">
    {/* Bottom readability gradient */}
    <rect x={0} y={H - 640} width={W} height={640} fill="url(#botScrimGrad)" />

    <IOSStatusBar />

    {/* Top Nav: LIVE | Following | For You | Search */}
    <g transform="translate(0, 146)">
      {/* LIVE pill */}
      <rect
        x={44}
        y={-22}
        width={88}
        height={44}
        rx={12}
        fill="none"
        stroke="rgba(255,255,255,0.85)"
        strokeWidth={3.5}
      />
      <text
        x={88}
        y={9}
        fill="#FFFFFF"
        fontSize={24}
        fontWeight={800}
        fontFamily={FONT_UI}
        textAnchor="middle"
      >
        LIVE
      </text>

      {/* Center Tabs */}
      <text
        x={385}
        y={10}
        fill="rgba(255,255,255,0.62)"
        fontSize={38}
        fontWeight={600}
        fontFamily={FONT_UI}
        textAnchor="middle"
      >
        Following
      </text>
      <text
        x={620}
        y={10}
        fill="#FFFFFF"
        fontSize={40}
        fontWeight={800}
        fontFamily={FONT_UI}
        textAnchor="middle"
      >
        For You
      </text>
      <rect x={576} y={24} width={88} height={7} rx={3.5} fill="#FFFFFF" />

      {/* Search icon */}
      <g transform="translate(976, -24)" stroke="#FFFFFF" strokeWidth={5.5} fill="none">
        <circle cx={22} cy={22} r={19} />
        <line x1={37} y1={37} x2={52} y2={52} strokeLinecap="round" />
      </g>
    </g>

    {/* Right Engagement Action Rail */}
    <g transform="translate(976, 870)" textAnchor="middle" fontFamily={FONT_UI}>
      {/* Creator Avatar + Red Plus Badge */}
      <g transform="translate(0, 0)">
        <circle cx={0} cy={0} r={54} fill="#2A2927" stroke="#FFFFFF" strokeWidth={4.5} />
        <circle cx={0} cy={-12} r={18} fill="#D97757" opacity={0.9} />
        <path d="M-28 32 C-24 10, 24 10, 28 32" fill="#D97757" opacity={0.9} />
        <circle cx={0} cy={52} r={20} fill="#FE2C55" />
        <path d="M-9 52 H9 M0 43 V61" stroke="#FFFFFF" strokeWidth={5} strokeLinecap="round" />
      </g>

      {/* Like Heart */}
      <g transform="translate(0, 150)">
        <path
          d="M0 36 C-48 4, -52 -32, -26 -42 C-10 -48, 0 -32, 0 -24 C0 -32, 10 -48, 26 -42 C52 -32, 48 4, 0 36 Z"
          fill="#FFFFFF"
        />
        <text y={74} fill="#FFFFFF" fontSize={29} fontWeight={700}>
          142.8K
        </text>
      </g>

      {/* Comment Bubble */}
      <g transform="translate(0, 300)">
        <path
          d="M-38 -30 H38 C46 -30 50 -24 50 -16 V16 C50 24 44 30 36 30 H12 L-8 46 L-6 30 H-36 C-44 30 -50 24 -50 16 V-16 C-50 -24 -46 -30 -38 -30 Z"
          fill="#FFFFFF"
        />
        <circle cx={-18} cy={0} r={5.5} fill="#191918" />
        <circle cx={0} cy={0} r={5.5} fill="#191918" />
        <circle cx={18} cy={0} r={5.5} fill="#191918" />
        <text y={80} fill="#FFFFFF" fontSize={29} fontWeight={700}>
          1,842
        </text>
      </g>

      {/* Bookmark / Favorite */}
      <g transform="translate(0, 452)">
        <path
          d="M-28 -36 H28 C32 -36 35 -33 35 -29 V38 L0 18 L-35 38 V-29 C-35 -33 -32 -36 -28 -36 Z"
          fill="#FFFFFF"
        />
        <text y={76} fill="#FFFFFF" fontSize={29} fontWeight={700}>
          24.1K
        </text>
      </g>

      {/* Share Arrow */}
      <g transform="translate(0, 598)">
        <path
          d="M8 -34 L46 0 L8 32 V14 C-18 14 -36 22 -46 40 C-42 6 -22 -14 8 -14 Z"
          fill="#FFFFFF"
        />
        <text y={76} fill="#FFFFFF" fontSize={29} fontWeight={700}>
          9,410
        </text>
      </g>

      {/* Spinning Vinyl Audio Disc */}
      <g transform="translate(0, 750)">
        <circle cx={0} cy={0} r={48} fill="#1A1A1A" stroke="#3A3A3A" strokeWidth={10} />
        <circle cx={0} cy={0} r={24} fill="#D97757" />
        <circle cx={0} cy={0} r={7} fill="#111111" />
      </g>
    </g>

    {/* Bottom-Left Creator Handle, Caption & Audio Ticker */}
    <g transform="translate(38, 1465)" fontFamily={FONT_UI}>
      <text x={0} y={0} fill="#FFFFFF" fontSize={38} fontWeight={700}>
        @yourhandle
      </text>
      {/* Verified Check */}
      <circle cx={268} cy={-12} r={14} fill="#20D5EC" />
      <path
        d="M261 -12 L266 -7 L276 -18"
        fill="none"
        stroke="#FFFFFF"
        strokeWidth={4}
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      <text x={0} y={56} fill="rgba(255,255,255,0.95)" fontSize={34} fontWeight={400}>
        Wait until the end for the exact edit...
      </text>
      <text x={0} y={102} fill="#FFFFFF" fontSize={34} fontWeight={600}>
        #capcut #shortform #viral
        <tspan fill="rgba(255,255,255,0.68)" fontWeight={400}>
          {"  "}more
        </tspan>
      </text>

      {/* Scrolling Sound Row */}
      <g transform="translate(0, 158)">
        <path
          d="M6 12 V-16 L30 -22 V6"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth={4.5}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx={1} cy={12} r={7} fill="#FFFFFF" />
        <circle cx={25} cy={6} r={7} fill="#FFFFFF" />
        <text x={48} y={10} fill="#FFFFFF" fontSize={31} fontWeight={500}>
          Original sound - @yourhandle
        </text>
      </g>
    </g>

    {/* Bottom Native TikTok Tab Bar */}
    <g transform={`translate(0, ${H - 196})`}>
      <rect x={0} y={0} width={W} height={196} fill="rgba(0,0,0,0.92)" />
      {/* Thin scrub progress bar */}
      <rect x={0} y={0} width={W} height={4} fill="rgba(255,255,255,0.22)" />
      <rect x={0} y={0} width={Math.max(24, W * progressFrac)} height={4} fill="#FFFFFF" />

      <g transform="translate(0, 56)" fontFamily={FONT_UI} fontSize={23} fontWeight={600} textAnchor="middle">
        {/* Home */}
        <g transform="translate(108, 0)">
          <path d="M-24 6 L0 -18 L24 6 V28 H8 V12 H-8 V28 H-24 Z" fill="#FFFFFF" />
          <text y={64} fill="#FFFFFF">Home</text>
        </g>
        {/* Friends */}
        <g transform="translate(314, 0)" opacity={0.65}>
          <circle cx={-10} cy={-4} r={13} fill="none" stroke="#FFFFFF" strokeWidth={4} />
          <path d="M-30 26 C-28 10, 8 10, 10 26" fill="none" stroke="#FFFFFF" strokeWidth={4} />
          <circle cx={16} cy={-2} r={10} fill="none" stroke="#FFFFFF" strokeWidth={3.5} />
          <text y={64} fill="#FFFFFF">Friends</text>
        </g>
        {/* Iconic TikTok Cyan/Pink Create + Button */}
        <g transform="translate(540, 12)">
          <rect x={-52} y={-28} width={96} height={60} rx={16} fill="#25F4EE" />
          <rect x={-40} y={-28} width={96} height={60} rx={16} fill="#FE2C55" />
          <rect x={-46} y={-28} width={92} height={60} rx={16} fill="#FFFFFF" />
          <path d="M-14 2 H14 M0 -12 V16" stroke="#111111" strokeWidth={7} strokeLinecap="round" />
        </g>
        {/* Inbox */}
        <g transform="translate(766, 0)" opacity={0.68}>
          <rect x={-24} y={-14} width={48} height={38} rx={8} fill="none" stroke="#FFFFFF" strokeWidth={4} />
          <path d="M-24 -6 L0 10 L24 -6" fill="none" stroke="#FFFFFF" strokeWidth={4} />
          <circle cx={24} cy={-16} r={15} fill="#FE2C55" />
          <text x={24} y={-8} fill="#FFFFFF" fontSize={20} fontWeight={800}>3</text>
          <text y={64} fill="#FFFFFF">Inbox</text>
        </g>
        {/* Profile */}
        <g transform="translate(972, 0)" opacity={0.68}>
          <circle cx={0} cy={-6} r={13} fill="none" stroke="#FFFFFF" strokeWidth={4} />
          <path d="M-24 26 C-20 8, 20 8, 24 26" fill="none" stroke="#FFFFFF" strokeWidth={4} />
          <text y={64} fill="#FFFFFF">Profile</text>
        </g>
      </g>
    </g>

    <HomeIndicator />
  </g>
);

/** 2. Authentic Instagram Reels Native iOS UI Overlay */
const ReelsUI: React.FC = () => (
  <g filter="url(#uiTextShadow)">
    <rect x={0} y={H - 620} width={W} height={620} fill="url(#botScrimGrad)" />
    <IOSStatusBar />

    {/* Top Bar: Reels ⌄  & Camera Icon */}
    <g transform="translate(0, 152)" fontFamily={FONT_UI}>
      <text x={48} y={12} fill="#FFFFFF" fontSize={50} fontWeight={700}>
        Reels
      </text>
      <path
        d="M196 -6 L210 8 L224 -6"
        fill="none"
        stroke="#FFFFFF"
        strokeWidth={5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Camera Icon */}
      <g transform="translate(966, -24)" fill="none" stroke="#FFFFFF" strokeWidth={5}>
        <rect x={0} y={8} width={58} height={44} rx={12} />
        <path d="M16 8 L22 -2 H36 L42 8" />
        <circle cx={29} cy={30} r={11} />
      </g>
    </g>

    {/* Right Action Rail (Instagram thin-stroke aesthetic) */}
    <g transform="translate(982, 1030)" textAnchor="middle" fontFamily={FONT_UI}>
      {/* Heart Outline */}
      <g transform="translate(0, 0)">
        <path
          d="M0 32 C-42 2, -46 -28, -22 -36 C-8 -41, 0 -27, 0 -20 C0 -27, 8 -41, 22 -36 C46 -28, 42 2, 0 32 Z"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth={6}
          strokeLinejoin="round"
        />
        <text y={72} fill="#FFFFFF" fontSize={28} fontWeight={600}>
          84.2K
        </text>
      </g>

      {/* Comment */}
      <g transform="translate(0, 155)">
        <path
          d="M0 -34 C24 -34 38 -18 38 0 C38 18 24 32 4 32 C-4 32 -12 30 -18 26 L-36 34 L-28 16 C-34 10 -38 4 -38 -2 C-38 -20 -22 -34 0 -34 Z"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth={6}
          strokeLinejoin="round"
        />
        <text y={74} fill="#FFFFFF" fontSize={28} fontWeight={600}>
          612
        </text>
      </g>

      {/* Paper Plane Share */}
      <g transform="translate(0, 312)">
        <path
          d="M-34 -16 L36 -30 L8 34 L-4 4 Z M-4 4 L36 -30"
          fill="none"
          stroke="#FFFFFF"
          strokeWidth={5.5}
          strokeLinejoin="round"
        />
        <text y={76} fill="#FFFFFF" fontSize={28} fontWeight={600}>
          14.3K
        </text>
      </g>

      {/* 3-dot Menu */}
      <g transform="translate(0, 444)" fill="#FFFFFF">
        <circle cx={-18} cy={0} r={5.5} />
        <circle cx={0} cy={0} r={5.5} />
        <circle cx={18} cy={0} r={5.5} />
      </g>

      {/* Rounded-square Audio Cover */}
      <g transform="translate(0, 540)">
        <rect
          x={-34}
          y={-34}
          width={68}
          height={68}
          rx={16}
          fill="#262422"
          stroke="#FFFFFF"
          strokeWidth={4.5}
        />
        <circle cx={0} cy={0} r={14} fill="#D97757" />
      </g>
    </g>

    {/* Bottom-Left Reels Profile + Follow Pill + Caption + Audio Pill */}
    <g transform="translate(42, 1442)" fontFamily={FONT_UI}>
      {/* Story-ring Avatar */}
      <circle cx={40} cy={0} r={40} fill="none" stroke="url(#igRingGrad)" strokeWidth={5.5} />
      <circle cx={40} cy={0} r={32} fill="#2A2927" />
      <circle cx={40} cy={-6} r={11} fill="#FAF9F5" opacity={0.8} />

      <text x={98} y={12} fill="#FFFFFF" fontSize={35} fontWeight={700}>
        yourhandle
      </text>

      {/* Follow Pill */}
      <rect
        x={318}
        y={-22}
        width={136}
        height={48}
        rx={14}
        fill="rgba(255,255,255,0.14)"
        stroke="rgba(255,255,255,0.78)"
        strokeWidth={3}
      />
      <text x={386} y={11} fill="#FFFFFF" fontSize={27} fontWeight={600} textAnchor="middle">
        Follow
      </text>

      {/* Caption */}
      <text x={0} y={84} fill="#FFFFFF" fontSize={33} fontWeight={400}>
        The retention edit that doubled our reach...
        <tspan fill="rgba(255,255,255,0.65)"> more</tspan>
      </text>

      {/* Frosted Audio Pill */}
      <g transform="translate(0, 126)">
        <rect
          x={0}
          y={0}
          width={480}
          height={54}
          rx={27}
          fill="rgba(0,0,0,0.42)"
          stroke="rgba(255,255,255,0.28)"
          strokeWidth={2}
        />
        <text x={24} y={37} fill="#FFFFFF" fontSize={27} fontWeight={500}>
          ♫  Original audio · yourhandle
        </text>
      </g>
    </g>

    {/* Bottom Instagram Native Tab Bar */}
    <g transform={`translate(0, ${H - 186})`}>
      <rect x={0} y={0} width={W} height={186} fill="rgba(0,0,0,0.92)" />
      <g transform="translate(0, 62)" stroke="#FFFFFF" strokeWidth={4.8} fill="none">
        {/* Home */}
        <path d="M84 4 L108 -18 L132 4 V26 H84 Z" opacity={0.7} />
        {/* Search */}
        <g transform="translate(302, -16)" opacity={0.7}>
          <circle cx={18} cy={18} r={16} />
          <line x1={30} y1={30} x2={44} y2={44} strokeLinecap="round" />
        </g>
        {/* Create + */}
        <g transform="translate(516, -16)" opacity={0.7}>
          <rect x={0} y={0} width={44} height={44} rx={12} />
          <path d="M12 22 H32 M22 12 V32" strokeLinecap="round" />
        </g>
        {/* Reels Active Clapperboard */}
        <g transform="translate(738, -16)">
          <rect x={0} y={0} width={46} height={44} rx={12} fill="#FFFFFF" />
          <path d="M18 16 L32 24 L18 32 Z" fill="#000000" stroke="none" />
        </g>
        {/* Profile */}
        <circle cx={968} cy={6} r={21} fill="#3A3835" stroke="#FFFFFF" strokeWidth={3.5} />
      </g>
    </g>
    <HomeIndicator />
  </g>
);

/** 3. Authentic YouTube Shorts Native iOS UI Overlay */
const ShortsUI: React.FC<{ progressFrac: number }> = ({ progressFrac }) => (
  <g filter="url(#uiTextShadow)">
    <rect x={0} y={H - 600} width={W} height={600} fill="url(#botScrimGrad)" />
    <IOSStatusBar />

    {/* Top Bar: Shorts | Search | Camera | More */}
    <g transform="translate(0, 152)" fontFamily={FONT_UI}>
      <text x={48} y={12} fill="#FFFFFF" fontSize={48} fontWeight={800}>
        Shorts
      </text>
      <g transform="translate(835, -24)" stroke="#FFFFFF" strokeWidth={5} fill="none">
        <circle cx={20} cy={20} r={17} />
        <line x1={33} y1={33} x2={46} y2={46} strokeLinecap="round" />
      </g>
      <g transform="translate(925, -20)" fill="#FFFFFF">
        <circle cx={60} cy={8} r={5.5} />
        <circle cx={60} cy={24} r={5.5} />
        <circle cx={60} cy={40} r={5.5} />
      </g>
    </g>

    {/* Right Action Rail (YouTube Shorts) */}
    <g transform="translate(976, 910)" textAnchor="middle" fontFamily={FONT_UI}>
      {/* Thumbs Up */}
      <g transform="translate(0, 0)">
        <path
          d="M-24 24 H18 C24 24 28 20 30 14 L36 -8 C38 -14 34 -20 26 -20 H4 L8 -38 C10 -44 6 -50 0 -50 L-22 -18 V24 Z M-40 -16 H-28 V24 H-40 Z"
          fill="#FFFFFF"
        />
        <text y={64} fill="#FFFFFF" fontSize={27} fontWeight={600}>
          96K
        </text>
      </g>

      {/* Thumbs Down */}
      <g transform="translate(0, 148)">
        <g transform="scale(1, -1) translate(0, 18)">
          <path
            d="M-24 24 H18 C24 24 28 20 30 14 L36 -8 C38 -14 34 -20 26 -20 H4 L8 -38 C10 -44 6 -50 0 -50 L-22 -18 V24 Z M-40 -16 H-28 V24 H-40 Z"
            fill="#FFFFFF"
          />
        </g>
        <text y={64} fill="#FFFFFF" fontSize={26} fontWeight={600}>
          Dislike
        </text>
      </g>

      {/* Comments */}
      <g transform="translate(0, 300)">
        <path
          d="M-34 -28 H34 C40 -28 44 -24 44 -18 V18 C44 24 40 28 34 28 H-12 L-34 44 V-28 Z"
          fill="#FFFFFF"
        />
        <text y={76} fill="#FFFFFF" fontSize={27} fontWeight={600}>
          1.2K
        </text>
      </g>

      {/* Share */}
      <g transform="translate(0, 448)">
        <path
          d="M8 -30 L42 0 L8 28 V12 C-16 12 -32 20 -42 36 C-38 4 -18 -14 8 -14 Z"
          fill="#FFFFFF"
        />
        <text y={72} fill="#FFFFFF" fontSize={26} fontWeight={600}>
          Share
        </text>
      </g>

      {/* Remix */}
      <g transform="translate(0, 588)">
        <rect x={-26} y={-24} width={52} height={44} rx={10} fill="none" stroke="#FFFFFF" strokeWidth={5.5} />
        <path d="M-10 -6 L12 6 L-10 18 Z" fill="#FFFFFF" />
        <text y={56} fill="#FFFFFF" fontSize={25} fontWeight={600}>
          Remix
        </text>
      </g>

      {/* Sound Thumbnail */}
      <g transform="translate(0, 706)">
        <rect x={-34} y={-34} width={68} height={68} rx={14} fill="#262422" stroke="#FFFFFF" strokeWidth={3.5} />
        <rect x={-16} y={-16} width={32} height={32} rx={6} fill="#FF0000" opacity={0.85} />
      </g>
    </g>

    {/* Bottom-Left Channel + White Subscribe Pill + Title */}
    <g transform="translate(42, 1456)" fontFamily={FONT_UI}>
      <circle cx={34} cy={0} r={34} fill="#2A2927" stroke="#FFFFFF" strokeWidth={3} />
      <text x={84} y={11} fill="#FFFFFF" fontSize={34} fontWeight={700}>
        @yourchannel
      </text>
      <rect x={346} y={-24} width={174} height={52} rx={26} fill="#FFFFFF" />
      <text x={433} y={11} fill="#0F0F0F" fontSize={27} fontWeight={700} textAnchor="middle">
        Subscribe
      </text>

      <text x={0} y={80} fill="#FFFFFF" fontSize={35} fontWeight={500}>
        How to escape the 200-view cap in 15s
      </text>
      <text x={0} y={136} fill="rgba(255,255,255,0.88)" fontSize={29} fontWeight={500}>
        ♫  Original Sound · @yourchannel
      </text>
    </g>

    {/* YouTube Red Progress Bar + Bottom Tab Bar */}
    <g transform={`translate(0, ${H - 190})`}>
      <rect x={0} y={0} width={W} height={190} fill="rgba(15,15,15,0.94)" />
      <rect x={0} y={0} width={W} height={6} fill="rgba(255,255,255,0.26)" />
      <rect x={0} y={0} width={Math.max(28, W * progressFrac)} height={6} fill="#FF0000" />

      <g transform="translate(0, 60)" fontFamily={FONT_UI} fontSize={22} fontWeight={600} textAnchor="middle">
        <text x={108} y={56} fill="rgba(255,255,255,0.65)">Home</text>
        <text x={324} y={56} fill="#FFFFFF">Shorts</text>
        <circle cx={540} cy={12} r={28} fill="none" stroke="#FFFFFF" strokeWidth={4} opacity={0.85} />
        <path d="M528 12 H552 M540 0 V24" stroke="#FFFFFF" strokeWidth={4.5} strokeLinecap="round" />
        <text x={756} y={56} fill="rgba(255,255,255,0.65)">Subs</text>
        <text x={972} y={56} fill="rgba(255,255,255,0.65)">You</text>
      </g>
    </g>
    <HomeIndicator />
  </g>
);

export const SafeZoneOverlay: React.FC<SafeZoneOverlayProps> = ({
  preset,
  showChrome,
  showSafeGuide = true,
  ocrTimeline,
  quantizedTimeSec,
  progressFrac = 0.25,
}) => {
  const zone = SAFEZONE_PRESETS[preset];
  const sx = zone.xMin * W;
  const sy = zone.yMin * H;
  const sw = (zone.xMax - zone.xMin) * W;
  const sh = (zone.yMax - zone.yMin) * H;

  const activeBoxes = ocrTimeline.filter(
    (obs) => Math.abs(obs.time_sec - quantizedTimeSec) <= 0.32
  );

  return (
    <svg
      className="safezone-svg"
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="xMidYMid meet"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="topScrimGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="rgba(0,0,0,0.58)" />
          <stop offset="100%" stopColor="rgba(0,0,0,0)" />
        </linearGradient>
        <linearGradient id="botScrimGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="rgba(0,0,0,0)" />
          <stop offset="55%" stopColor="rgba(0,0,0,0.45)" />
          <stop offset="100%" stopColor="rgba(0,0,0,0.82)" />
        </linearGradient>
        <linearGradient id="igRingGrad" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0%" stopColor="#FEDA75" />
          <stop offset="40%" stopColor="#FA7E1E" />
          <stop offset="72%" stopColor="#D62976" />
          <stop offset="100%" stopColor="#962FBF" />
        </linearGradient>
        <filter id="uiTextShadow" x="-10%" y="-10%" width="120%" height="120%">
          <feDropShadow dx="0" dy="2" stdDeviation="4" floodColor="rgba(0,0,0,0.55)" />
        </filter>
      </defs>

      {/* Authentic Native App UI Mockup */}
      {showChrome && (
        <g>
          {preset === "tiktok" && <TikTokUI progressFrac={progressFrac} />}
          {preset === "reels" && <ReelsUI />}
          {preset === "shorts" && <ShortsUI progressFrac={progressFrac} />}

          {/* Optional Safe-Area Guide (always shown for universal_capcut, toggleable for real apps) */}
          {(showSafeGuide || preset === "universal_capcut") && (
            <g>
              {preset === "universal_capcut" && (
                <>
                  <rect x={0} y={0} width={W} height={sy} fill="rgba(25, 25, 24, 0.36)" />
                  <rect
                    x={0}
                    y={sy + sh}
                    width={W}
                    height={H - (sy + sh)}
                    fill="rgba(25, 25, 24, 0.44)"
                  />
                  <rect x={0} y={sy} width={sx} height={sh} fill="rgba(25, 25, 24, 0.24)" />
                  <rect
                    x={sx + sw}
                    y={sy}
                    width={W - (sx + sw)}
                    height={sh}
                    fill="rgba(25, 25, 24, 0.34)"
                  />
                </>
              )}
              <rect
                x={sx}
                y={sy}
                width={sw}
                height={sh}
                fill="none"
                stroke="#D97757"
                strokeWidth={preset === "universal_capcut" ? 4.5 : 3.5}
                strokeDasharray="16 12"
                strokeOpacity={preset === "universal_capcut" ? 0.92 : 0.72}
                rx={16}
              />
              <rect
                x={sx + 14}
                y={sy + 14}
                width={preset === "universal_capcut" ? 495 : 335}
                height={42}
                rx={10}
                fill="rgba(25, 25, 24, 0.68)"
              />
              <text
                x={sx + 28}
                y={sy + 42}
                fill="#FAF9F5"
                fontSize={23}
                fontFamily={FONT_UI}
                fontWeight={600}
              >
                {preset === "universal_capcut"
                  ? "Universal Safe Zone (All 3 Apps)"
                  : "Safe Caption Zone"}
              </text>
            </g>
          )}
        </g>
      )}

      {/* Live detected caption boxes (red warning when covered by real app UI) */}
      {activeBoxes.map((obs, idx) => {
        const [x1, y1, x2, y2] = obs.bbox_norm;
        const occ = occludedFraction(obs.bbox_norm, zone);
        const isOccluded = occ > 0.1;
        const bx = x1 * W;
        const by = y1 * H;
        const bw = Math.max(10, (x2 - x1) * W);
        const bh = Math.max(10, (y2 - y1) * H);

        return (
          <g key={`${obs.time_sec}-${idx}`}>
            <rect
              x={bx}
              y={by}
              width={bw}
              height={bh}
              rx={8}
              className={isOccluded ? "ocr-box-occluded" : undefined}
              fill={isOccluded ? "rgba(184, 58, 58, 0.25)" : "rgba(61, 122, 90, 0.16)"}
              stroke={isOccluded ? "#B83A3A" : "#3D7A5A"}
              strokeWidth={isOccluded ? 6 : 4}
            />
            {isOccluded && (
              <g>
                <rect
                  x={Math.min(W - 320, Math.max(10, bx))}
                  y={Math.max(10, by - 46)}
                  width={310}
                  height={40}
                  rx={8}
                  fill="#B83A3A"
                />
                <text
                  x={Math.min(W - 320, Math.max(10, bx)) + 14}
                  y={Math.max(37, by - 19)}
                  fill="#FAF9F5"
                  fontSize={23}
                  fontWeight={600}
                  fontFamily={FONT_UI}
                >
                  Hidden by app UI ({Math.round(occ * 100)}%)
                </text>
              </g>
            )}
          </g>
        );
      })}
    </svg>
  );
};
