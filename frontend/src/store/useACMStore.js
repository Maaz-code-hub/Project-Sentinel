/**
 * ACM Data Store — Zustand
 * Polls backend every 3s; real-time push via WebSocket with auto-reconnect.
 */
import { create } from 'zustand'
import axios from 'axios'

const API = 'http://localhost:8000/api'

const useACMStore = create((set, get) => ({
  satellites:    [],
  debris:        [],
  conjunctions:  [],
  stats:         {},
  simTime:       0,
  isConnected:   false,
  wsConnected:   false,
  lastUpdate:    null,
  selectedSatId: null,

  setSelectedSat: (id) => set({ selectedSatId: id }),

  fetchSnapshot: async () => {
    try {
      const [snap, conj] = await Promise.all([
        axios.get(`${API}/visualization/snapshot`),
        axios.get(`${API}/conjunctions`),
      ])
      set({
        satellites:   snap.data.satellites   ?? [],
        debris:       snap.data.debris       ?? [],
        stats:        snap.data.stats        ?? {},
        simTime:      snap.data.sim_time     ?? 0,
        conjunctions: conj.data.conjunctions ?? [],
        isConnected:  true,
        lastUpdate:   Date.now(),
      })
    } catch {
      set({ isConnected: false })
    }
  },

  mergeWsUpdate: (data) => {
    if (data.type === 'STATUS') {
      set({
        satellites:   data.snapshot?.satellites   ?? get().satellites,
        debris:       data.snapshot?.debris       ?? get().debris,
        stats:        data.snapshot?.stats        ?? get().stats,
        simTime:      data.snapshot?.sim_time     ?? get().simTime,
        conjunctions: data.conjunctions           ?? get().conjunctions,
        isConnected:  true,
        lastUpdate:   Date.now(),
      })
    }
  },

  simulateStep: async (seconds = 3600) => {
    await axios.post(`${API}/simulate/step`, { step_seconds: seconds })
    get().fetchSnapshot()
  },

  postTelemetry: async (objects) => {
    await axios.post(`${API}/telemetry`, {
      timestamp: new Date().toISOString(),
      objects,
    })
  },
}))

// ── Data feed init ──────────────────────────────────────────────────────────
export function initDataFeed() {
  useACMStore.getState().fetchSnapshot()
  const pollId = setInterval(() => useACMStore.getState().fetchSnapshot(), 3000)

  // Auto-advance simulation by 300s every 20s of wall time — keeps data alive
  const simId = setInterval(async () => {
    try {
      await axios.post(`${API}/simulate/step`, { step_seconds: 300 })
    } catch {}
  }, 20000)

  let ws
  const connectWs = () => {
    try {
      ws = new WebSocket('ws://localhost:8000/ws/status')
      ws.onmessage = (e) => {
        try { useACMStore.getState().mergeWsUpdate(JSON.parse(e.data)) } catch {}
      }
      ws.onopen  = () => useACMStore.setState({ wsConnected: true })
      ws.onclose = () => {
        useACMStore.setState({ wsConnected: false })
        setTimeout(connectWs, 3000)   // auto-reconnect
      }
      ws.onerror = () => ws.close()
    } catch {}
  }
  connectWs()

  return () => {
    clearInterval(pollId)
    clearInterval(simId)
    try { ws?.close() } catch {}
  }
}

export default useACMStore
