import './PulseHalo.css'

export default function PulseHalo() {
  return (
    <svg className="halo" viewBox="-160 -120 320 240" aria-hidden="true">
      <polygon
        className="halo__hex halo__hex--back"
        points="0,-96 92,-48 92,48 0,96 -92,48 -92,-48"
      />
      <polygon
        className="halo__hex halo__hex--front"
        points="0,-84 80,-42 80,42 0,84 -80,42 -80,-42"
      />
      <g className="halo__ticks">
        <line x1="-130" y1="-64" x2="-96" y2="-48" />
        <line x1="96" y1="48" x2="130" y2="64" />
        <line x1="-130" y1="64" x2="-96" y2="48" />
        <line x1="96" y1="-48" x2="130" y2="-64" />
      </g>
    </svg>
  )
}
