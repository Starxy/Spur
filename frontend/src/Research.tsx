import { Avatar } from "./Avatar"

// The same three identities appear in the starter roster and in the workbench.
export function Research() {
  return (
    <div className="research-art" aria-hidden="true">
      <svg viewBox="0 0 326 194" fill="none" strokeLinecap="round" strokeLinejoin="round">
        <defs>
          <pattern id="dots" width="13" height="13" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r=".95" fill="var(--control-border)" />
          </pattern>
        </defs>
        <rect x="4" y="17" width="316" height="161" rx="55" fill="url(#dots)" />
        <path d="M13 165h299" stroke="var(--control-hover)" strokeWidth="1.5" />
        <g transform="rotate(-9 144 86)">
          <path d="M85 37h28l8 9h64v105H85z" fill="#e4b660" stroke="#b98026" strokeWidth="1.5" />
          <rect x="92" y="49" width="86" height="100" rx="4" fill="#fff" stroke="var(--border)" strokeWidth="1.5" />
          <path d="M102 63h52m-52 8h29" stroke="var(--control-border)" strokeWidth="3" />
        </g>
        <g transform="rotate(8 201 81)" strokeWidth="1.6">
          <rect x="140" y="21" width="102" height="123" rx="6" fill="#fff" stroke="var(--control-hover)" />
          <path d="M153 37h39" stroke="var(--accent)" strokeWidth="4" />
          <path d="M153 47h73m-73 8h59m-59 62h72m-72 8h36" stroke="var(--border)" strokeWidth="2.6" />
          <rect x="152" y="65" width="76" height="42" rx="3" fill="var(--accent-soft)" />
          <path d="m158 99 16-13 14 6 15-15 17-5" stroke="var(--accent)" strokeWidth="2.4" />
          {[
            [158, 99],
            [174, 86],
            [188, 92],
            [203, 77],
            [220, 72],
          ].map(([x, y]) => (
            <circle key={x} cx={x} cy={y} r="3" fill="var(--accent)" stroke="white" />
          ))}
          <path d="M218 29v-8a5 5 0 0 1 10 0v14a3 3 0 1 1-6 0V24" stroke="var(--muted)" />
        </g>
        <path
          d="m52 44 2 7 7 2-7 2-2 7-2-7-7-2 7-2zm215 9 1.5 5.5L274 60l-5.5 1.5L267 67l-1.5-5.5L260 60l5.5-1.5z"
          fill="#e9af51"
        />
        <circle cx="82" cy="165" rx="1" r="1" fill="var(--accent-border)" />
      </svg>
      <span className="art-face first">
        <Avatar color="indigo" size={62} />
      </span>
      <span className="art-face second">
        <Avatar color="jade" size={74} />
      </span>
      <span className="art-face third">
        <Avatar color="sky" size={58} />
      </span>
    </div>
  )
}
