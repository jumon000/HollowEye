import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import "./styles.css";
import { api } from "./lib/api";
import Overview from "./pages/Overview";
import Live from "./pages/Live";
import Alerts from "./pages/Alerts";
import Search from "./pages/Search";
import Rules from "./pages/Rules";
import Chat from "./pages/Chat";
import Logs from "./pages/Logs";

const nav: [string, string][] = [["/", "Briefing"], ["/live", "Live Analysis"], ["/logs", "Logs"], ["/alerts", "Alerts"], ["/search", "Indexed Frames"], ["/chat", "Ask the Agent"], ["/rules", "Rules"]];

function Shell() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let stop = false;
    const tick = async () => { try { const h = await api.health(); if (h.ready) { if (!stop) setReady(true); return; } } catch { /* server cold */ } if (!stop) setTimeout(tick, 1500); };
    tick(); return () => { stop = true; };
  }, []);
  if (!ready) return <div className="wake"><div className="spin" /><div style={{ fontSize: 18, fontWeight: 600 }}>Waking up the server…</div><div style={{ color: "#aab6cc" }}>The free tier sleeps when idle; this takes up to a minute.</div></div>;
  return (
    <div className="app">
      <aside className="side">
        <div className="brand">
          <svg width="30" height="30" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#F6F1E4" /><circle cx="16" cy="16" r="7" fill="none" stroke="#0B1F3A" strokeWidth="2.5" /><circle cx="16" cy="16" r="2.6" fill="#0B1F3A" /></svg>
          <div>HollowEye<small>drone security analyst</small></div>
        </div>
        <nav className="nav">{nav.map(([to, label]) => <NavLink key={to} to={to} end={to === "/"}>{label}</NavLink>)}</nav>
        <div className="foot">Telemetry + video → events → memory → rules → alerts</div>
      </aside>
      <main className="main">
        <Routes><Route path="/" element={<Overview />} /><Route path="/live" element={<Live />} />
          <Route path="/logs" element={<Logs />} /><Route path="/alerts" element={<Alerts />} />
          <Route path="/search" element={<Search />} /><Route path="/rules" element={<Rules />} /><Route path="/chat" element={<Chat />} /></Routes>
      </main>
    </div>);
}
ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><BrowserRouter><Shell /></BrowserRouter></React.StrictMode>);
