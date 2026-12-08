"use client";

import React from "react";

interface NaqaaBrandMarkProps {
  size?: number;
  className?: string;
}

/**
 * Bespoke Sanctuary vector emblem matching brand/naqaa_logo_full.svg
 * and mobile native app icons across all platforms.
 */
export function NaqaaBrandMark({ size = 44, className = "" }: NaqaaBrandMarkProps) {
  const uid = React.useId().replace(/:/g, "");
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 1024 1024"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-label="شعار نقاء التلاوة"
    >
      <defs>
        <radialGradient id={`${uid}-bg`} cx="50%" cy="32%" r="72%">
          <stop offset="0%" stopColor="#17855B" />
          <stop offset="52%" stopColor="#083222" />
          <stop offset="100%" stopColor="#03120D" />
        </radialGradient>
        <linearGradient id={`${uid}-gold`} x1="220" y1="160" x2="800" y2="860" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FBF0C4" />
          <stop offset="48%" stopColor="#DFB953" />
          <stop offset="100%" stopColor="#9A7218" />
        </linearGradient>
        <linearGradient id={`${uid}-jade`} x1="512" y1="290" x2="512" y2="660" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#66EDB9" />
          <stop offset="55%" stopColor="#1DB983" />
          <stop offset="100%" stopColor="#0F7751" />
        </linearGradient>
      </defs>

      <rect width="1024" height="1024" rx="224" fill={`url(#${uid}-bg)`} />
      <rect
        x="24"
        y="24"
        width="976"
        height="976"
        rx="204"
        stroke={`url(#${uid}-gold)`}
        strokeOpacity="0.28"
        strokeWidth="6"
      />

      {/* Rub-el-Hizb outer double-square octagram */}
      <g opacity="0.28">
        <rect
          x="208"
          y="208"
          width="608"
          height="608"
          rx="44"
          stroke={`url(#${uid}-gold)`}
          strokeWidth="12"
        />
        <rect
          x="208"
          y="208"
          width="608"
          height="608"
          rx="44"
          transform="rotate(45 512 512)"
          stroke={`url(#${uid}-gold)`}
          strokeWidth="12"
        />
      </g>

      {/* Pointed Mihrab Sanctuary Arch */}
      <path
        d="M 512 162 C 378 265, 294 388, 294 562 L 294 696 C 294 720, 312 736, 336 736 L 688 736 C 712 736, 730 720, 730 696 L 730 562 C 730 388, 646 265, 512 162 Z"
        fill="#041911"
        fillOpacity="0.72"
        stroke={`url(#${uid}-gold)`}
        strokeWidth="16"
        strokeLinejoin="round"
      />
      <path
        d="M 512 198 C 398 288, 326 402, 326 560 L 326 686 L 698 686 L 698 560 C 698 402, 626 288, 512 198 Z"
        stroke={`url(#${uid}-gold)`}
        strokeOpacity="0.45"
        strokeWidth="6"
        strokeLinejoin="round"
      />

      {/* Crescent moon finial */}
      <path
        d="M 526 112 A 28 28 0 1 0 538 156 A 21 21 0 1 1 526 112 Z"
        fill={`url(#${uid}-gold)`}
      />

      {/* 7-Pillar Harmonic Equalizer inside Mihrab */}
      <g strokeLinecap="round">
        <rect x="366" y="458" width="24" height="156" rx="12" fill={`url(#${uid}-jade)`} opacity="0.86" />
        <rect x="408" y="394" width="24" height="220" rx="12" fill={`url(#${uid}-jade)`} />
        <rect x="450" y="340" width="26" height="274" rx="13" fill={`url(#${uid}-gold)`} />
        <rect x="498" y="294" width="28" height="320" rx="14" fill={`url(#${uid}-gold)`} />
        <rect x="548" y="340" width="26" height="274" rx="13" fill={`url(#${uid}-gold)`} />
        <rect x="592" y="394" width="24" height="220" rx="12" fill={`url(#${uid}-jade)`} />
        <rect x="634" y="458" width="24" height="156" rx="12" fill={`url(#${uid}-jade)`} opacity="0.86" />
      </g>
      <circle cx="512" cy="264" r="10" fill="#FBF0C4" />

      {/* Dual Mushaf Pages Cradle & Spine Diamond */}
      <path
        d="M 272 720 C 350 698, 444 714, 512 764 C 580 714, 674 698, 752 720 L 732 766 C 656 746, 574 762, 512 806 C 450 762, 368 746, 292 766 Z"
        fill={`url(#${uid}-gold)`}
      />
      <path d="M 512 820 L 528 844 L 512 868 L 496 844 Z" fill="#FBF0C4" />
    </svg>
  );
}
