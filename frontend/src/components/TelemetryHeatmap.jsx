/**
 * TelemetryHeatmap — D3 Grid Heatmap
 * Rows = satellites, Columns = [Fuel%, ΔV Used, Conjunctions Avoided]
 * Color: green (good) → yellow → red (critical)
 */
import React, { useRef, useEffect } from 'react'
import * as d3 from 'd3'
import useACMStore from '../store/useACMStore'

const COLS = [
  { key: 'fuel',            label: 'FUEL %',    min: 0,   max: 100, invert: false },
  { key: 'dv_used_ms',      label: 'ΔV m/s',   min: 0,   max: 150, invert: false },
  { key: 'conjunctions_avoided', label: 'AVOIDED', min: 0, max: 10, invert: false },
]

function colorFor(col, value) {
  const t = Math.max(0, Math.min(1, (value - col.min) / (col.max - col.min)))
  // For fuel: green at 100%, red at 0%  →  invert when fuel
  const v = col.key === 'fuel' ? 1 - t : t
  if (v < 0.33) return '#00ff9d'
  if (v < 0.66) return '#ffd600'
  return '#ff3b5c'
}

export default function TelemetryHeatmap() {
  const svgRef     = useRef(null)
  const satellites = useACMStore(s => s.satellites)

  const safeSats = (Array.isArray(satellites) ? satellites : []).slice(0, 50)

  useEffect(() => {
    const el = svgRef.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    if (width < 10) return

    const marginL = 60, marginT = 22, marginR = 8, marginB = 16
    const innerW = width - marginL - marginR
    const innerH = height - marginT - marginB

    const nRows = Math.max(safeSats.length, 1)
    const nCols = COLS.length

    const cellW = innerW / nCols
    const cellH = Math.max(4, Math.min(20, innerH / nRows))

    const svg = d3.select(el)
    svg.selectAll('*').remove()

    const g = svg.append('g').attr('transform', `translate(${marginL},${marginT})`)

    // ── Column headers ────────────────────────────────────────────────────────
    COLS.forEach((col, ci) => {
      g.append('text')
        .attr('x', ci * cellW + cellW / 2)
        .attr('y', -8)
        .attr('text-anchor', 'middle')
        .attr('font-size', 8)
        .attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .attr('letter-spacing', 0.06)
        .text(col.label)
    })

    // ── Rows ──────────────────────────────────────────────────────────────────
    safeSats.forEach((sat, ri) => {
      // Row label (abbreviated)
      g.append('text')
        .attr('x', -4)
        .attr('y', ri * cellH + cellH * 0.7)
        .attr('text-anchor', 'end')
        .attr('font-size', Math.min(9, cellH * 0.6))
        .attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .text(sat.id?.slice(-5) ?? '?')

      COLS.forEach((col, ci) => {
        const rawVal = sat[col.key] ?? 0
        const clr    = colorFor(col, rawVal)

        g.append('rect')
          .attr('x', ci * cellW + 1)
          .attr('y', ri * cellH + 1)
          .attr('width', cellW - 2)
          .attr('height', cellH - 2)
          .attr('rx', 2)
          .attr('fill', clr)
          .attr('fill-opacity', 0.85)
          .append('title')
          .text(`${sat.id} · ${col.label}: ${rawVal.toFixed(1)}`)
      })
    })

    // ── Summary stats ─────────────────────────────────────────────────────────
    if (safeSats.length > 0) {
      const fuels  = safeSats.map(s => s.fuel ?? 0)
      const avgFuel = fuels.reduce((a, b) => a + b, 0) / fuels.length
      const minFuel = Math.min(...fuels)
      svg.append('text')
        .attr('x', marginL)
        .attr('y', height - 2)
        .attr('font-size', 8)
        .attr('font-family', 'var(--font-mono)')
        .attr('fill', 'var(--text-muted)')
        .text(`avg fuel: ${avgFuel.toFixed(1)}%  min: ${minFuel.toFixed(1)}%  sats: ${safeSats.length}`)
    }

  }, [satellites])

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="panel-title">🔥 Telemetry Heatmap</span>
        <span style={{ fontSize:9, color:'var(--text-muted)', fontFamily:'var(--font-mono)' }}>
          {safeSats.length} satellites
        </span>
      </div>
      <div className="panel-body">
        <svg ref={svgRef} width="100%" height="100%" />
      </div>
    </div>
  )
}
