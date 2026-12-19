import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes } from "react-router-dom";
import "./styles.css";
import { api } from "./lib/api";
import Splash, { Eye } from "./components/Splash";
import Detection from "./pages/Detection";
import Replay from "./pages/Replay";
import Search from "./pages/Search";
import Logs from "./pages/Logs";

const tabs: [string, string][] = [["/", "Detection"], ["/replay", "Replay"], ["/search", "Search"], ["/logs", "Logs"]];
const initialTheme = () => localStorage.getItem("he-theme") ?? "light";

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
      <Link to="/" className="logo"><Eye size={32} />Hollow Eye</Link>
      <nav className="nav">{tabs.map(([to, label]) => <NavLink key={to} to={to} end={to === "/"}>{label}</NavLink>)}</nav>
      <button className="theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Toggle colour theme">{theme === "dark" ? "☀" : "☾"}</button>
    </header>
    <main className="main">
      {!ready ? <div className="wake"><div className="spin" /><div>Waking up… this can take a minute.</div></div> :
        <Routes><Route path="/" element={<Detection />} /><Route path="/replay" element={<Replay />} /><Route path="/search" element={<Search />} />
          <Route path="/logs" element={<Logs />} /><Route path="*" element={<Navigate to="/" replace />} /></Routes>}
    </main>
  </>);
}
ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><BrowserRouter><Shell /></BrowserRouter></React.StrictMode>);
