/**
 * ConjunctionBullseye — D3 Polar Chart
 * Shows approaching debris around the selected satellite.
 * Concentric rings at 1 km, 5 km, 10 km.
 * Color: RED < 1 km, YELLOW < 5 km, GREEN otherwise.
 */
import React, { useRef, useEffect } from 'react'
import * as d3 from 'd3'
import useACMStore from '../store/useACMStore'

export default function ConjunctionBullseye() {
  const svgRef       = useRef(null)
  const conjunctions = useACMStore(s => s.conjunctions)
  const selectedId   = useACMStore(s => s.selectedSatId)
  const satellites   = useACMStore(s => s.satellites)

  const safeConj = Array.isArray(conjunctions) ? conjunctions : []
  const activeSat = selectedId || (satellites[0]?.id ?? null)

  // Filter conjunctions for active satellite (or show worst if none selected)
  const relevant = activeSat
    ? safeConj.filter(c => c.satellite_id === activeSat)
    : safeConj.slice(0, 12)

  useEffect(() => {
    const el = svgRef.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    if (width < 10 || height < 10) return

    const cx = width / 2
    const cy = height / 2
    const R  = Math.min(cx, cy) * 0.85   // max ring radius

    const maxDist = 10.0  // km — max display distance
    const rScale  = d3.scaleLinear().domain([0, maxDist]).range([0, R])

    const svg = d3.select(el)
    svg.selectAll('*').remove()

    // ── Background rings ────────────────────────────────────────────────────
    const g = svg.append('g').attr('transform', `translate(${cx},${cy})`)

    const ringDists = [1, 5, 10]
    const ringColors = ['rgba(255,59,92,0.25)', 'rgba(255,214,0,0.15)', 'rgba(0,212,255,0.08)']

    ringDists.forEach((d_km, i) => {
      g.append('circle')
        .attr('r', rScale(d_km))
        .attr('fill', ringColors[i])
        .attr('stroke', i === 0 ? 'rgba(255,59,92,0.5)' : i === 1 ? 'rgba(255,214,0,0.3)' : 'rgba(0,212,255,0.2)')
        .attr('stroke-width', 1)
        .attr('stroke-dasharray', i > 0 ? '4,4' : null)
    })

    // ── Axis spokes ─────────────────────────────────────────────────────────
    for (let angle = 0; angle < 360; angle += 45) {
      const rad = angle * Math.PI / 180
      g.append('line')
        .attr('x1', 0).attr('y1', 0)
        .attr('x2', Math.cos(rad) * R).attr('y2', Math.sin(rad) * R)
        .attr('stroke', 'rgba(42,100,180,0.2)')
        .attr('stroke-width', 0.5)
    }

    // ── Distance labels ─────────────────────────────────────────────────────
    ringDists.forEach(d_km => {
      g.append('text')
        .attr('x', 3)
        .attr('y', -rScale(d_km) + 3)
        .attr('font-size', 8)
        .attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .text(`${d_km} km`)
    })

    // ── Centre satellite ─────────────────────────────────────────────────────
    g.append('circle').attr('r', 8)
      .attr('fill', 'none')
      .attr('stroke', 'var(--cyan)')
      .attr('stroke-width', 2)
    g.append('line').attr('x1', -12).attr('x2', 12).attr('stroke', 'var(--cyan)').attr('stroke-width', 1.5)
    g.append('line').attr('y1', -12).attr('y2', 12).attr('stroke', 'var(--cyan)').attr('stroke-width', 1.5)

    // ── Debris dots ──────────────────────────────────────────────────────────
    relevant.forEach((c, i) => {
      const dist = Math.min(c.miss_distance_km ?? maxDist, maxDist)
      const angle = ((c.tca_seconds ?? 0) / 100 + i * 37) % 360  // spread by TCA
      const rad   = angle * Math.PI / 180
      const x     = Math.cos(rad) * rScale(dist)
      const y     = Math.sin(rad) * rScale(dist)

      const color = c.risk_level === 'RED' ? 'var(--red)'
        : c.risk_level === 'YELLOW' ? 'var(--yellow)'
        : 'var(--green)'

      g.append('circle')
        .attr('cx', x).attr('cy', y)
        .attr('r', c.risk_level === 'RED' ? 6 : 4)
        .attr('fill', color)
        .attr('fill-opacity', 0.8)
        .attr('stroke', 'rgba(255,255,255,0.3)')
        .attr('stroke-width', 0.5)

      g.append('title').text(
        `${c.debris_id}\nDist: ${(c.miss_distance_km ?? 0).toFixed(3)} km\nTCA: ${(c.tca_seconds / 3600).toFixed(2)}h\nPc: ${(c.probability ?? 0).toFixed(4)}`
      )
    })

    // ── Empty state ──────────────────────────────────────────────────────────
    if (relevant.length === 0) {
      g.append('text')
        .attr('text-anchor', 'middle')
        .attr('dy', R * 0.55)
        .attr('font-size', 10)
        .attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .text('NO CONJUNCTIONS DETECTED')
    }

  }, [conjunctions, selectedId, satellites])

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">🎯 Conjunction Bullseye</span>
        <div style={{ display:'flex', gap:6, alignItems:'center' }}>
          {activeSat && <span style={{ fontSize:9, color:'var(--text-muted)', fontFamily:'var(--font-mono)' }}>{activeSat}</span>}
          {relevant.length > 0 && (
            <span className={`panel-badge ${relevant.some(c => c.risk_level === 'RED') ? 'badge-red' : 'badge-yellow'}`}>
              {relevant.length} THREATS
            </span>
          )}
        </div>
      </div>
      <div className="panel-body">
        <svg ref={svgRef} width="100%" height="100%" />
      </div>
    </div>
  )
}
