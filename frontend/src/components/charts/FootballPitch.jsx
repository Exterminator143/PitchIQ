export function PitchLines() {
  return <g fill="none" stroke="#8bb8e3" strokeWidth=".35" aria-hidden="true">
    <rect x=".5" y=".5" width="119" height="79" rx="1"/>
    <path d="M60 .5v79 M.5 18h17.5v44H.5 M119.5 18H102v44h17.5 M.5 30h5.5v20H.5 M119.5 30H114v20h5.5"/>
    <circle cx="60" cy="40" r="10"/><circle cx="60" cy="40" r=".5" fill="currentColor"/>
    <circle cx="12" cy="40" r=".4" fill="currentColor"/><circle cx="108" cy="40" r=".4" fill="currentColor"/>
    <path d="M18 32a10 10 0 0 1 0 16m84-16a10 10 0 0 0 0 16"/>
  </g>
}

export default function FootballPitch({ children, title }) {
  return <svg viewBox="0 0 120 80" className="football-pitch" role="group" aria-label={title}>
    <title>{title}</title><PitchLines/>{children}
  </svg>
}

