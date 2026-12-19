import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import "./styles.css";
import { api } from "./lib/api";
import Splash, { Eye } from "./components/Splash";
import Dashboard from "./pages/Dashboard";
import Overview from "./pages/Overview";
import Live from "./pages/Live";
import Alerts from "./pages/Alerts";
import Search from "./pages/Search";
import Rules from "./pages/Rules";
import Chat from "./pages/Chat";
import Logs from "./pages/Logs";

const tabs: [string, string][] = [["/", "Dashboard"], ["/search", "Search"], ["/replay", "Replay"]];
const more: [string, string][] = [["/briefing", "Briefing"], ["/alerts", "Alerts"], ["/logs", "Logs"], ["/rules", "All rules"]];
const initialTheme = () => localStorage.getItem("he-theme") ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");

function Shell() {
  const [ready, setReady] = useState(false);
  const [splash, setSplash] = useState(() => !sessionStorage.getItem("he-splash"));
  const [theme, setTheme] = useState(initialTheme);
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem("he-theme", theme); }, [theme]);
  useEffect(() => {
    let stop = false;
    const tick = async () => { try { const h = await api.health(); if (h.ready) { if (!stop) setReady(true); return; } } catch { /* server cold */ } if (!stop) setTimeout(tick, 1500); };
    tick(); return () => { stop = true; };
  }, []);
  return (<>
    {splash && <Splash onDone={() => { sessionStorage.setItem("he-splash", "1"); setSplash(false); }} />}
    <header className="bar-top">
      <Link to="/" className="logo"><Eye size={34} />HOLLOW EYE</Link>
      <nav className="tabsbar">{tabs.map(([to, label]) => <NavLink key={to} to={to} end={to === "/"}>{label}</NavLink>)}</nav>
      <nav className="more">{more.map(([to, label]) => <NavLink key={to} to={to}>{label}</NavLink>)}
        <button className="theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Toggle colour theme">{theme === "dark" ? "☀ Light" : "☾ Dark"}</button></nav>
    </header>
    <main className="main">
      {!ready ? <div className="wake"><div className="spin" /><div style={{ fontSize: 17, fontWeight: 600 }}>Waking up the server…</div><div>The free tier sleeps when idle; this takes up to a minute.</div></div> :
        <Routes><Route path="/" element={<Dashboard />} /><Route path="/search" element={<Search />} /><Route path="/replay" element={<Live />} /><Route path="/live" element={<Live />} />
          <Route path="/briefing" element={<Overview />} /><Route path="/alerts" element={<Alerts />} /><Route path="/logs" element={<Logs />} />
          <Route path="/rules" element={<Rules />} /><Route path="/chat" element={<Chat />} /></Routes>}
    </main>
  </>);
}
ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><BrowserRouter><Shell /></BrowserRouter></React.StrictMode>);
