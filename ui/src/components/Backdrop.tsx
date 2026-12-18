import './Backdrop.css'

export default function Backdrop() {
  return (
    <div className="backdrop" aria-hidden="true">
      <svg className="backdrop__bands" viewBox="0 0 1000 100" preserveAspectRatio="none">
        <path d="M440 46L1000 10V24Z" fill="var(--ink)" />
        <path d="M0 100V86L1000 44V66L580 100Z" fill="var(--ink)" />
        <path d="M0 74L320 58L0 70Z" fill="var(--accent)" />
      </svg>
    </div>
  )
}
