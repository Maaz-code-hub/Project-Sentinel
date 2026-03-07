/**
 * StatusBar — Bottom live stats strip
 */
import React from 'react'
import useACMStore from '../store/useACMStore'

export default function StatusBar() {
  const satellites  = useACMStore(s => s.satellites)
  const debris      = useACMStore(s => s.debris)
  const conjunctions= useACMStore(s => s.conjunctions)
  const stats       = useACMStore(s => s.stats)
  const simTime     = useACMStore(s => s.simTime)
  const isConnected = useACMStore(s => s.isConnected)
  const wsConnected = useACMStore(s => s.wsConnected)
  const lastUpdate  = useACMStore(s => s.lastUpdate)

  const safeSats  = Array.isArray(satellites)  ? satellites  : []
  const safeConj  = Array.isArray(conjunctions) ? conjunctions: []
  const redCount  = safeConj.filter(c => c.risk_level === 'RED').length
  const maneuvering = safeSats.filter(s => s.status === 'MANEUVERING').length
  const warned      = safeSats.filter(s => s.status === 'CONJUNCTION_WARNING').length
  const lastUpdateStr = lastUpdate ? new Date(lastUpdate).toTimeString().slice(0, 8) : '—'

  return (
    <div className="status-bar">
      <span className="sb-item">
        <span>SATS</span>
        <span className="sb-val">{safeSats.length}/50</span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>DEBRIS</span>
        <span className="sb-val">{Array.isArray(debris) ? debris.length.toLocaleString() : '0'}</span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>CONJUNCTIONS</span>
        <span className="sb-val" style={{ color: redCount > 0 ? 'var(--red)' : 'var(--cyan)' }}>
          {safeConj.length} ({redCount} RED)
        </span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>MANEUVERING</span>
        <span className="sb-val" style={{ color: maneuvering > 0 ? 'var(--yellow)' : 'var(--cyan)' }}>
          {maneuvering}
        </span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>WARNED</span>
        <span className="sb-val" style={{ color: warned > 0 ? 'var(--orange)' : 'var(--cyan)' }}>
          {warned}
        </span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>FUEL</span>
        <span className="sb-val">{stats.mean_fuel_pct?.toFixed(1) ?? '—'}% avg / {stats.min_fuel_pct?.toFixed(1) ?? '—'}% min</span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>SIM</span>
        <span className="sb-val">{(simTime / 3600).toFixed(2)}h</span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>API</span>
        <span className="sb-val" style={{ color: isConnected ? 'var(--green)' : 'var(--red)' }}>
          {isConnected ? 'LIVE' : 'OFFLINE'}
        </span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>WS</span>
        <span className="sb-val" style={{ color: wsConnected ? 'var(--green)' : 'var(--text-muted)' }}>
          {wsConnected ? 'CONNECTED' : 'POLLING'}
        </span>
      </span>
      <span className="sb-sep">·</span>
      <span className="sb-item">
        <span>UPDATED</span>
        <span className="sb-val">{lastUpdateStr}</span>
      </span>
    </div>
  )
}
