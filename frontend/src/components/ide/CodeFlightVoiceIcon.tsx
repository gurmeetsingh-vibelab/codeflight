import React from "react";

export interface CodeFlightVoiceIconProps {
  className?: string;
  monochrome?: boolean;
}

/**
 * Custom CodeFlight Voice emblem: upward delta flight wing fused with subtle live
 * acoustic wave arcs — clean vector mark for both the bottom-center live voice orb
 * and the top-bar Voice Host trigger.
 */
export const CodeFlightVoiceIcon: React.FC<CodeFlightVoiceIconProps> = ({
  className = "w-5 h-5",
  monochrome = false
}) => {
  const gradId = React.useId();

  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {!monochrome && (
        <defs>
          <linearGradient id={gradId} x1="4" y1="28" x2="28" y2="4" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#38bdf8" />
            <stop offset="52%" stopColor="#818cf8" />
            <stop offset="100%" stopColor="#c084fc" />
          </linearGradient>
        </defs>
      )}

      {/* Subtle acoustic wave arcs */}
      <path
        d="M21.5 6.8C24.1 8.5 25.8 11.4 25.8 14.7"
        stroke={monochrome ? "currentColor" : `url(#${gradId})`}
        strokeWidth="2"
        strokeLinecap="round"
        opacity="0.9"
      />
      <path
        d="M24.2 3.8C27.9 6.3 30 10.3 30 14.8"
        stroke={monochrome ? "currentColor" : `url(#${gradId})`}
        strokeWidth="1.7"
        strokeLinecap="round"
        opacity="0.5"
      />

      {/* CodeFlight delta wing + forward flight split */}
      <path
        d="M4.2 16.4L22.4 7.6C23.3 7.15 24.2 8.05 23.75 8.95L14.95 27.15C14.5 28.08 13.15 27.98 12.85 26.98L10.95 20.45L4.42 18.55C3.42 18.25 3.32 16.85 4.2 16.4Z"
        fill={monochrome ? "currentColor" : `url(#${gradId})`}
      />

      {/* Crisp inner flight-path crease */}
      <path
        d="M11.2 20.2L19.6 11.8"
        stroke={monochrome ? "white" : "#0f172a"}
        strokeOpacity={monochrome ? "0.75" : "0.65"}
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
};
