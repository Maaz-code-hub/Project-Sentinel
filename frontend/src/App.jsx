/**
 * App.jsx — Orbital Insight Mission Control Dashboard
 * 2×2 grid with PanelErrorBoundary per panel.
 */
import React, { useEffect, Component } from 'react'
import useACMStore, { initDataFeed } from './store/useACMStore'
import GroundTrackMap       from './components/GroundTrackMap'
import ConjunctionBullseye  from './components/ConjunctionBullseye'
import TelemetryHeatmap     from './components/TelemetryHeatmap'
import ManeuverTimeline     from './components/ManeuverTimeline'
import StatusBar            from './components/StatusBar'

// ── Error Boundary ──────────────────────────────────────────────────────────
class PanelErrorBoundary extends Component {
  constructor(props) { super(props); this.state = { error: null } }
  static getDerivedStateFromError(error) { return { error } }
  render() {
    if (this.state.error) {
      return (
        <div className="panel" style={{ display:'flex', alignItems:'center', justifyContent:'center', flexDirection:'column', gap:8, padding:16 }}>
          <span style={{ fontSize:24 }}>⚠️</span>
          <span style={{ color:'var(--yellow)', fontFamily:'var(--font-mono)', fontSize:11 }}>
            {this.props.name} — panel error
          </span>
          <span style={{ color:'var(--text-muted)', fontFamily:'var(--font-mono)', fontSize:9, textAlign:'center', maxWidth:220 }}>
            {this.state.error.message}
          </span>
        </div>
      )
    }
    return this.props.children
  }
}

// ── App ─────────────────────────────────────────────────────────────────────
export default function App() {
  const satellites  = useACMStore(s => s.satellites)
  const conjunctions= useACMStore(s => s.conjunctions)
  const stats       = useACMStore(s => s.stats)
  const simTime     = useACMStore(s => s.simTime)
  const isConnected = useACMStore(s => s.isConnected)
  const debris      = useACMStore(s => s.debris)

  useEffect(() => {
    const cleanup = initDataFeed()
    return cleanup
  }, [])

  const redConj    = conjunctions.filter(c => c.risk_level === 'RED').length
  const yellowConj = conjunctions.filter(c => c.risk_level === 'YELLOW').length

  return (
    <div className="app-shell">
      {/* ── Header ── */}
      <header className="header">
        <div className="header-logo">
          <span className="orb">🛰️</span>
          <span>ORBITAL INSIGHT</span>
          <span style={{ fontSize:9, color:'var(--text-muted)', fontWeight:400, marginLeft:4 }}>
            ACM v1.0 · NSH 2026
          </span>
        </div>

        <div className="header-stats">
          <span className="stat-chip">
            <span>SATS</span>
            <span className="val">{satellites.length}</span>
          </span>
          <span className="stat-chip">
            <span>DEBRIS</span>
            <span className="val">{debris.length.toLocaleString()}</span>
          </span>
          <span className={`stat-chip ${redConj > 0 ? 'danger' : yellowConj > 0 ? 'warn' : ''}`}>
            <span>CONJUNCTIONS</span>
            <span className="val">{conjunctions.length}</span>
          </span>
          <span className="stat-chip">
            <span>SIM TIME</span>
            <span className="val">{(simTime / 3600).toFixed(1)}h</span>
          </span>
          <span className="stat-chip">
            <span>AVG FUEL</span>
            <span className="val">{stats.mean_fuel_pct?.toFixed(1) ?? '—'}%</span>
          </span>
        </div>

        <div className="sys-status">
          <span className="dot" />
          {isConnected ? 'MISSION CONTROL ONLINE' : 'CONNECTING...'}
        </div>
      </header>

      {/* ── Dashboard Grid ── */}
      <main className="dashboard-grid">
        <PanelErrorBoundary name="Ground Track Map">
          <GroundTrackMap />
        </PanelErrorBoundary>
        <PanelErrorBoundary name="Conjunction Bullseye">
          <ConjunctionBullseye />
        </PanelErrorBoundary>
        <PanelErrorBoundary name="Telemetry Heatmap">
          <TelemetryHeatmap />
        </PanelErrorBoundary>
        <PanelErrorBoundary name="Maneuver Timeline">
          <ManeuverTimeline />
        </PanelErrorBoundary>
      </main>

      {/* ── Status Bar ── */}
      <StatusBar />
    </div>
  )
}
