import type { Color } from "./api"

const paints = {
  jade: ["#e1edff", "#1967d2", "#133d86"],
  gold: ["#fff1ce", "#ef9c28", "#af5c04"],
  sky: ["#dff4ff", "#229acf", "#075885"],
  indigo: ["#ece7ff", "#8571de", "#4833a9"],
  rose: ["#ffe3ec", "#dd6687", "#ae335f"],
  plum: ["#f5e4fa", "#b76aca", "#822795"],
  clay: ["#ffe6d9", "#e97542", "#a44620"],
  leaf: ["#e8f2d5", "#7ba841", "#46701b"],
}

export function Avatar({
  color,
  size = 34,
  working = false,
}: {
  color?: Color
  size?: number
  working?: boolean
}) {
  if (!color)
    return (
      <span className="rs-avatar person" aria-hidden style={{ width: size, height: size }}>
        <svg viewBox="0 0 40 40">
          <circle cx="20" cy="20" r="20" fill="#f9e6d2" />
          <path d="M6 34q3-8 14-8t14 8a20 20 0 0 1-28 0" fill="#b66141" />
          <path d="M14 26q6-3 12 0l-6 7Z" fill="#fffaf3" />
          <rect x="9" y="7" width="22" height="21" rx="10" fill="#ffbf89" />
          <path d="M9 18C4 6 19 1 25 6c7 0 9 8 6 13l-4-7c-3 3-9 4-14 3l-4 5Z" fill="#583d35" />
          <g fill="#ffefdb" stroke="#4c3630" strokeWidth="1.7">
            <circle cx="15" cy="20" r="4" />
            <circle cx="25" cy="20" r="4" />
            <path d="M19 20h2" />
          </g>
        </svg>
      </span>
    )
  const [bg, fill, ink] = paints[color]
  return (
    <span
      className={"rs-avatar" + (working ? " working" : "")}
      aria-hidden
      style={{ width: size, height: size, backgroundColor: bg }}
    >
      <svg viewBox="0 0 40 40" fill={fill} stroke="none">
        {color === "jade" && (
          <>
            <path
              d="M20 16V9m0 1c-5 0-7-3-7-5 5 0 7 2 7 5Zm0 0c5 0 7-3 7-5-5 0-7 2-7 5Z"
              stroke={ink}
              strokeWidth="1.5"
            />
            <path d="M6 26Q6 12 20 12t14 14q0 7-14 7T6 26" />
            <path fill={ink} d="M8 29q12 4 24 0l-2 4q-10 3-20 0Z" />
          </>
        )}
        {color === "gold" && (
          <>
            <path d="m7 9 7 5h12l7-5-1 12q4 13-12 13T8 21Z" />
            <path fill={ink} d="m17 27 3 4 3-4Z" />
            <g fill="none" stroke={ink} strokeWidth="1.4">
              <circle cx="14" cy="22" r="6" />
              <circle cx="26" cy="22" r="6" />
            </g>
          </>
        )}
        {color === "sky" && (
          <>
            <g transform="rotate(-8 20 20)">
              <rect x="8" y="9" width="24" height="20" rx="6" fill={ink} />
              <rect x="6" y="14" width="28" height="19" rx="7" />
              <path d="M12 9h7" stroke={fill} strokeWidth="4" strokeLinecap="round" />
            </g>
          </>
        )}
        {color === "indigo" && (
          <>
            <path d="M12 32C2 30 3 20 9 17c-2-8 7-11 11-6 7-6 14 0 12 7 6 3 5 13-3 14Z" />
            <path d="m8 12 2-5 3-1-3-1-2-4-1 4-4 1 4 1Z" fill={ink} />
          </>
        )}
        {color === "rose" && (
          <>
            <path d="M17 8q3-4 6 0l11 18q2 6-5 6H11q-7 0-5-6Z" />
            <path fill={ink} d="M11 32h18q7 0 5-6Z" />
            <circle cx="29" cy="10" r="2" />
          </>
        )}
        {color === "plum" && <path d="M9 19C2 2 16 4 17 14h6c3-12 14-11 9 5 7 11-4 15-12 15S1 29 9 19Z" />}
        {color === "clay" && <path d="M20 5 35 18l-4 15H9L5 18Z" />}
        {color === "leaf" && <path d="M32 5C30 12 9 6 7 22 5 39 39 42 32 5Z" />}
        <g fill="white">
          <rect x="13.4" y="19.5" width="3.4" height="6" rx="1.7" />
          <rect x="23.2" y="19.5" width="3.4" height="6" rx="1.7" />
        </g>
        {color !== "gold" && (
          <path d="M18 27q2 2 4 0" fill="none" stroke={ink} strokeWidth="1.3" strokeLinecap="round" />
        )}
      </svg>
      {working && <i />}
    </span>
  )
}
