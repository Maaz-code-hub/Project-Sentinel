/**
 * GroundTrackMap — Leaflet + D3 overlay
 * Dark map with satellite markers, debris cloud (threat debris highlighted),
 * nearest-threat lines, and day/night terminator.
 */
import React, { useEffect, useRef } from 'react'
import { MapContainer, TileLayer, useMap } from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import * as d3 from 'd3'
import useACMStore from '../store/useACMStore'

const TILE_URL  = 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png'
const TILE_ATTR = '© OpenStreetMap contributors © CARTO'

function makeSatIcon(status, nearestKm) {
  const isHot = nearestKm != null && nearestKm < 15
  const cls = status === 'CONJUNCTION_WARNING' ? 'danger'
    : status === 'MANEUVERING' ? 'warn'
    : isHot ? 'warn' : ''
  return L.divIcon({
    className: '',
    html: `<div class="sat-marker ${cls}"></div>`,
    iconSize:   [10, 10],
    iconAnchor: [5, 5],
  })
}

function makeDebIcon(isThreat) {
  if (isThreat) {
    return L.divIcon({
      className: '',
      html: `<div style="width:5px;height:5px;border-radius:50%;background:rgba(255,140,0,0.85);box-shadow:0 0 5px rgba(255,140,0,0.6)"></div>`,
      iconSize:   [5, 5],
      iconAnchor: [2.5, 2.5],
    })
  }
  return L.divIcon({
    className: '',
    html: `<div class="deb-dot"></div>`,
    iconSize:   [3, 3],
    iconAnchor: [1.5, 1.5],
  })
}

// ── Inner component (must live inside MapContainer) ─────────────────────────
function MapLayer() {
  const map            = useMap()
  const satellites     = useACMStore(s => s.satellites)
  const debris         = useACMStore(s => s.debris)
  const setSelectedSat = useACMStore(s => s.setSelectedSat)

  const satMarkersRef  = useRef({})
  const debMarkersRef  = useRef([])
  const threatLineRef  = useRef([])
  const svgRef         = useRef(null)

  // ── Satellite markers ──────────────────────────────────────────────────────
  useEffect(() => {
    if (!map) return
    const safeSats = Array.isArray(satellites) ? satellites : []
    const existing = new Set(Object.keys(satMarkersRef.current))

    safeSats.forEach(sat => {
      if (!sat?.id) return
      try {
        const nearKm = sat.nearest_debris_km
        const icon   = makeSatIcon(sat.status, nearKm)

        const tipHtml = `
          <b>${sat.id}</b><br/>
          Alt: ${(sat.alt ?? 0).toFixed(1)} km<br/>
          Fuel: ${(sat.fuel ?? 0).toFixed(1)}%<br/>
          Status: <b style="color:${sat.status === 'CONJUNCTION_WARNING' ? '#ff3b5c' : sat.status === 'MANEUVERING' ? '#ffd600' : '#00ff9d'}">${sat.status}</b><br/>
          Nearest debris: <b style="color:${nearKm < 5 ? '#ff3b5c' : nearKm < 20 ? '#ffd600' : '#aaa'}">${nearKm?.toFixed(1) ?? '?'} km</b>
          (${sat.nearest_debris_id ?? ''})<br/>
          ${sat.conjunction_risk !== 'NONE' ? `⚠ TCA: ${sat.conjunction_tca_h?.toFixed(2)}h · miss: ${sat.conjunction_miss_km?.toFixed(3)} km · <b style="color:${sat.conjunction_risk === 'RED' ? '#ff3b5c' : '#ffd600'}">${sat.conjunction_risk}</b>` : ''}
        `
        if (satMarkersRef.current[sat.id]) {
          satMarkersRef.current[sat.id]
            .setLatLng([sat.lat ?? 0, sat.lon ?? 0])
            .setIcon(icon)
            .setTooltipContent(tipHtml)
        } else {
          const m = L.marker([sat.lat ?? 0, sat.lon ?? 0], {
            icon, zIndexOffset: 1000,
          })
            .addTo(map)
            .bindTooltip(tipHtml, { className: 'acm-tooltip', sticky: true })
            .on('click', () => setSelectedSat(sat.id))
          satMarkersRef.current[sat.id] = m
        }
        existing.delete(sat.id)
      } catch {}
    })

    existing.forEach(id => {
      try { satMarkersRef.current[id]?.remove() } catch {}
      delete satMarkersRef.current[id]
    })
  }, [satellites, map, setSelectedSat])

  // ── Nearest-threat lines (sat → nearest debris) ───────────────────────────
  useEffect(() => {
    if (!map) return
    threatLineRef.current.forEach(l => { try { l.remove() } catch {} })
    threatLineRef.current = []

    const safeSats = Array.isArray(satellites) ? satellites : []
    safeSats.forEach(sat => {
      if (!sat?.nearest_debris_lat || !sat?.nearest_debris_lon) return
      const km = sat.nearest_debris_km ?? 9999
      if (km > 50) return  // only draw lines for closer threats

      const color = km < 5 ? '#ff3b5c' : km < 20 ? '#ffd600' : '#666'
      const opacity = km < 5 ? 0.8 : km < 20 ? 0.5 : 0.25
      try {
        const line = L.polyline(
          [[sat.lat, sat.lon], [sat.nearest_debris_lat, sat.nearest_debris_lon]],
          { color, weight: 1, opacity, dashArray: '3,4' }
        ).addTo(map)
        threatLineRef.current.push(line)
      } catch {}
    })
  }, [satellites, map])

  // ── Debris cloud (threat debris in orange, normal debris grey) ─────────────
  useEffect(() => {
    if (!map) return
    debMarkersRef.current.forEach(m => { try { m.remove() } catch {} })
    debMarkersRef.current = []

    const safeDebs = Array.isArray(debris) ? debris : []
    // Draw all threat debris (col 4 = is_threat)
    const threats = safeDebs.filter(d => Array.isArray(d) && d[4] === 1)
    const normal  = safeDebs.filter(d => Array.isArray(d) && d[4] !== 1).slice(0, 1500)

    ;[...threats, ...normal].forEach(item => {
      if (!Array.isArray(item) || item.length < 3) return
      const isThreat = item[4] === 1
      try {
        const m = L.marker([item[1], item[2]], {
          icon: makeDebIcon(isThreat),
          interactive: false,
          zIndexOffset: isThreat ? 500 : 0,
        }).addTo(map)
        debMarkersRef.current.push(m)
      } catch {}
    })

    return () => {
      debMarkersRef.current.forEach(m => { try { m.remove() } catch {} })
      debMarkersRef.current = []
    }
  }, [debris, map])

  // ── Day/night terminator (D3 SVG) ─────────────────────────────────────────
  useEffect(() => {
    if (!map) return
    if (svgRef.current) { try { svgRef.current.remove() } catch {} svgRef.current = null }

    let svgEl
    try {
      svgEl = d3.select(map.getPanes().overlayPane)
        .append('svg')
        .style('position', 'absolute').style('top', '0').style('left', '0')
        .style('pointer-events', 'none').style('z-index', 400)
      svgRef.current = svgEl.node()
    } catch { return }

    const updateTerminator = () => {
      try {
        const size = map.getSize()
        svgEl.attr('width', size.x).attr('height', size.y)
        svgEl.selectAll('*').remove()

        const now  = new Date()
        const jd   = now / 86400000 + 2440587.5
        const D    = jd - 2451545
        const g    = (357.529 + 0.98560028 * D) % 360
        const q    = (280.459 + 0.98564736 * D) % 360
        const Ls   = (q + 1.915 * Math.sin(g * Math.PI / 180) + 0.020 * Math.sin(2 * g * Math.PI / 180)) % 360
        const e    = 23.439 - 0.00000036 * D
        const decl = Math.asin(Math.sin(e * Math.PI / 180) * Math.sin(Ls * Math.PI / 180))
        const sunLon    = -(((now.getUTCHours() * 60 + now.getUTCMinutes()) / 1440) * 360 - 180)
        const sunLatDeg = decl * 180 / Math.PI

        const defs = svgEl.append('defs')
        const grad = defs.append('linearGradient').attr('id', 'dn-grad')
          .attr('x1', '0').attr('x2', '1').attr('y1', '0').attr('y2', '0')
        grad.append('stop').attr('offset', '0%').attr('stop-color', '#000').attr('stop-opacity', 0.0)
        grad.append('stop').attr('offset', '48%').attr('stop-color', '#000').attr('stop-opacity', 0.0)
        grad.append('stop').attr('offset', '50%').attr('stop-color', '#000').attr('stop-opacity', 0.20)
        grad.append('stop').attr('offset', '100%').attr('stop-color', '#000').attr('stop-opacity', 0.20)

        svgEl.append('rect').attr('x', 0).attr('y', 0)
          .attr('width', size.x).attr('height', size.y).attr('fill', 'url(#dn-grad)')

        const pt = map.latLngToContainerPoint([sunLatDeg, sunLon])
        svgEl.append('circle').attr('cx', pt.x).attr('cy', pt.y).attr('r', 7)
          .attr('fill', 'rgba(255,220,50,0.75)').attr('stroke', '#ffd000').attr('stroke-width', 1.5)
      } catch {}
    }

    updateTerminator()
    map.on('move zoom resize', updateTerminator)
    const tid = setInterval(updateTerminator, 10000)

    return () => {
      clearInterval(tid)
      try { map.off('move zoom resize', updateTerminator) } catch {}
    }
  }, [map])

  return null
}

// ── Main exported component ───────────────────────────────────────────────────
export default function GroundTrackMap() {
  const satellites   = useACMStore(s => s.satellites)
  const conjunctions = useACMStore(s => s.conjunctions)
  const safeSats     = Array.isArray(satellites) ? satellites : []
  const redCount     = Array.isArray(conjunctions)
    ? conjunctions.filter(c => c?.risk_level === 'RED').length : 0

  // Count sats with near threats
  const hotSats = safeSats.filter(s => (s.nearest_debris_km ?? 9999) < 20).length

  return (
    <div className="panel map-panel">
      <div className="panel-header">
        <span className="panel-title">🌍 Ground Track Map</span>
        <div style={{ display:'flex', gap:6, alignItems:'center' }}>
          <span style={{ fontSize:9, color:'var(--text-muted)', fontFamily:'var(--font-mono)' }}>
            <span style={{ color:'rgba(255,140,0,0.9)' }}>●</span> threat debris &nbsp;
            <span style={{ color:'rgba(100,120,200,0.7)' }}>●</span> normal
          </span>
          {hotSats > 0 && <span className="panel-badge badge-yellow">⚡ {hotSats} near threats</span>}
          {redCount > 0 && <span className="panel-badge badge-red">⚠ {redCount} RED</span>}
        </div>
      </div>
      <div className="panel-body">
        <MapContainer
          center={[20, 0]} zoom={2}
          zoomControl={false}
          style={{ width:'100%', height:'100%' }}
          attributionControl={false}
        >
          <TileLayer url={TILE_URL} attribution={TILE_ATTR} />
          <MapLayer />
        </MapContainer>
      </div>
    </div>
  )
}
