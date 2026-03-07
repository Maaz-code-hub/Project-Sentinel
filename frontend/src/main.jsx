import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './index.css'

// StrictMode DISABLED intentionally — Leaflet map does not support
// React 18's double-effect invocation and will crash on init.
ReactDOM.createRoot(document.getElementById('root')).render(<App />)
