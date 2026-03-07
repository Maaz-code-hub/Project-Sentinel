/**
 * ManeuverTimeline — D3 Gantt Chart
 * Shows burn windows, thruster cooldowns, and conjunction events per satellite.
 * Y-axis = satellites with active maneuvers.
 * X-axis = simulation time (hours).
 */
import React, { useRef, useEffect } from 'react'
import * as d3 from 'd3'
import useACMStore from '../store/useACMStore'

export default function ManeuverTimeline() {
  const svgRef       = useRef(null)
  const satellites   = useACMStore(s => s.satellites)
  const conjunctions = useACMStore(s => s.conjunctions)
  const simTime      = useACMStore(s => s.simTime)

  const safeSats  = Array.isArray(satellites) ? satellites : []
  const safeConj  = Array.isArray(conjunctions) ? conjunctions : []

  // Only show sats that are MANEUVERING, CONJUNCTION_WARNING, or have burns
  const activeSats = safeSats.filter(s =>
    s.status !== 'NOMINAL' || safeConj.some(c => c.satellite_id === s.id)
  ).slice(0, 15)

  useEffect(() => {
    const el = svgRef.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    if (width < 10 || height < 10) return

    const marginL = 68, marginT = 24, marginR = 12, marginB = 28
    const innerW = width - marginL - marginR
    const innerH = height - marginT - marginB

    const COOLDOWN_S = 600
    const BURN_DUR   = 30   // visual burn duration in seconds

    // Time window: ±4 hours around simTime
    const t0 = Math.max(0, simTime - 3600)
    const t1 = simTime + 14400   // 4h ahead

    const xScale = d3.scaleLinear().domain([t0, t1]).range([0, innerW])
    const nRows  = Math.max(activeSats.length, 5)
    const rowH   = Math.max(14, Math.min(32, (innerH - 4) / nRows))

    const svg = d3.select(el)
    svg.selectAll('*').remove()

    // Background
    svg.append('rect').attr('width', width).attr('height', height)
      .attr('fill', 'none')

    const g = svg.append('g').attr('transform', `translate(${marginL},${marginT})`)

    // ── Grid lines ─────────────────────────────────────────────────────────────
    const ticks = xScale.ticks(6)
    ticks.forEach(t => {
      g.append('line')
        .attr('x1', xScale(t)).attr('x2', xScale(t))
        .attr('y1', 0).attr('y2', innerH)
        .attr('stroke', 'rgba(42,100,180,0.15)')
        .attr('stroke-width', 0.5)
      g.append('text')
        .attr('x', xScale(t)).attr('y', innerH + 14)
        .attr('text-anchor', 'middle')
        .attr('font-size', 8).attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .text(`${(t / 3600).toFixed(1)}h`)
    })

    // ── Now line ──────────────────────────────────────────────────────────────
    const nowX = xScale(simTime)
    g.append('line')
      .attr('x1', nowX).attr('x2', nowX)
      .attr('y1', 0).attr('y2', innerH)
      .attr('stroke', 'var(--cyan)')
      .attr('stroke-width', 1.5)
      .attr('stroke-dasharray', '3,2')
    g.append('text')
      .attr('x', nowX + 3).attr('y', 9)
      .attr('font-size', 8).attr('font-family', 'var(--font-mono)')
      .attr('fill', 'var(--cyan)')
      .text('NOW')

    // ── Rows ──────────────────────────────────────────────────────────────────
    activeSats.forEach((sat, ri) => {
      const y   = ri * rowH
      const lbl = sat.id?.slice(-6) ?? '?'

      // Row background
      g.append('rect')
        .attr('x', 0).attr('y', y + 1)
        .attr('width', innerW).attr('height', rowH - 2)
        .attr('fill', ri % 2 === 0 ? 'rgba(255,255,255,0.02)' : 'none')
        .attr('rx', 2)

      // Row label
      svg.append('text')
        .attr('x', marginL - 5)
        .attr('y', marginT + y + rowH * 0.67)
        .attr('text-anchor', 'end')
        .attr('font-size', Math.min(9, rowH * 0.55))
        .attr('font-family', 'var(--font-mono)')
        .attr('fill', sat.status === 'CONJUNCTION_WARNING' ? 'var(--red)'
          : sat.status === 'MANEUVERING' ? 'var(--yellow)' : 'var(--text-muted)')
        .text(lbl)

      // Conjunction markers (diamonds)
      safeConj.filter(c => c.satellite_id === sat.id).forEach(c => {
        const tcaAbs = simTime + (c.tca_seconds ?? 0)
        if (tcaAbs < t0 || tcaAbs > t1) return
        const cx = xScale(tcaAbs)
        const cy = y + rowH / 2
        const sz = rowH * 0.4
        const colr = c.risk_level === 'RED' ? 'var(--red)' : 'var(--yellow)'
        g.append('polygon')
          .attr('points', `${cx},${cy - sz} ${cx + sz},${cy} ${cx},${cy + sz} ${cx - sz},${cy}`)
          .attr('fill', colr).attr('fill-opacity', 0.8)
          .attr('stroke', 'rgba(255,255,255,0.4)').attr('stroke-width', 0.5)
          .append('title').text(`${c.debris_id} TCA: ${(c.tca_seconds/3600).toFixed(2)}h dist: ${c.miss_distance_km?.toFixed(3)} km`)
      })

      // For MANEUVERING satellites, show a notional burn + cooldown bar
      if (sat.status === 'MANEUVERING' || sat.burns > 0) {
        const burnStart = simTime
        const burnEnd   = burnStart + BURN_DUR
        const cdEnd     = burnStart + COOLDOWN_S

        if (burnEnd <= t1 && burnStart >= t0) {
          g.append('rect')
            .attr('x', xScale(burnStart)).attr('y', y + rowH * 0.2)
            .attr('width', Math.max(3, xScale(burnEnd) - xScale(burnStart)))
            .attr('height', rowH * 0.6).attr('rx', 2)
            .attr('fill', 'var(--cyan)').attr('fill-opacity', 0.85)
        }
        if (cdEnd <= t1 && burnEnd >= t0) {
          g.append('rect')
            .attr('x', xScale(Math.max(burnEnd, t0))).attr('y', y + rowH * 0.3)
            .attr('width', Math.max(2, xScale(cdEnd) - xScale(Math.max(burnEnd, t0))))
            .attr('height', rowH * 0.4).attr('rx', 2)
            .attr('fill', 'rgba(100,100,140,0.5)')
        }
      }
    })

    // ── Empty state ───────────────────────────────────────────────────────────
    if (activeSats.length === 0) {
      g.append('text')
        .attr('x', innerW / 2).attr('y', innerH / 2)
        .attr('text-anchor', 'middle')
        .attr('font-size', 10).attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .text('ALL SATELLITES NOMINAL — NO ACTIVE MANEUVERS')
    }

    // ── Legend ─────────────────────────────────────────────────────────────────
    const legendData = [
      { color: 'var(--cyan)',                     label: 'Burn Window' },
      { color: 'rgba(100,100,140,0.5)',           label: 'Cooldown' },
      { color: 'var(--red)',                      label: 'RED Conjunction' },
      { color: 'var(--yellow)',                   label: 'YELLOW Conjunction' },
    ]
    legendData.forEach((d, i) => {
      const lx = i * 130
      svg.append('rect')
        .attr('x', marginL + lx).attr('y', height - 14)
        .attr('width', 10).attr('height', 8).attr('rx', 2).attr('fill', d.color)
      svg.append('text')
        .attr('x', marginL + lx + 13).attr('y', height - 7)
        .attr('font-size', 8).attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)').text(d.label)
    })

  }, [satellites, conjunctions, simTime])

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">📅 Maneuver Timeline</span>
        <span style={{ fontSize:9, color:'var(--text-muted)', fontFamily:'var(--font-mono)' }}>
          t = {(simTime / 3600).toFixed(2)}h sim
        </span>
      </div>
      <div className="panel-body">
        <svg ref={svgRef} width="100%" height="100%" />
      </div>
    </div>
  )
}
