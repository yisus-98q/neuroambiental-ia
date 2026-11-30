import { useEffect, useState, type ReactNode } from "react";
import { FloatingAssistant } from "../components/FloatingAssistant";
import { Icon } from "../components/Icon";
import { MENU, MENU_GROUPS, TOP_SECTIONS } from "../modules/menu";
import { usePrefs, type Theme } from "../services/prefs";
import { setResearch, useResearch } from "../services/research";
import type { Dashboard, ModuleInfo, User } from "../services/types";
import { useApi } from "../services/useApi";

interface Props { route: string; user: User; onLogout: () => void; children: ReactNode }

const STATUS_COLOR: Record<string, string> = { operativo: "var(--green-500)", parcial: "var(--tech-400)", en_desarrollo: "#6f7f8f" };
const THEMES: { v: Theme; icon: string; label: string }[] = [
  { v: "dark", icon: "moon", label: "Tema oscuro" }, { v: "light", icon: "sun", label: "Tema claro" }, { v: "auto", icon: "settings", label: "Tema del sistema" },
];

function readClosed(): string[] {
  try { return JSON.parse(localStorage.getItem("na_closed_groups") || "[]"); } catch { return []; }
}

function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 30_000); return () => clearInterval(t); }, []);
  return now;
}

export function Shell({ route, user, onLogout, children }: Props) {
  const [open, setOpen] = useState(false);
  const [closed, setClosed] = useState<string[]>(readClosed);
  const { theme, setTheme, perf, setPerf, collapsed, setCollapsed } = usePrefs();
  const rs = useResearch();
  const mods = useApi<ModuleInfo[]>("/api/neurocore/modules");
  const health = useApi<{ status: string; database: string }>("/api/health");
  const dash = useApi<Dashboard>("/api/dashboard");
  const now = useClock();
  const status = Object.fromEntries((mods.data ?? []).map((m) => [m.key, m.status]));
  const current = MENU.find((m) => route.startsWith(m.path));
  const canResearch = rs.puede_activar;
  const showResearch = canResearch && rs.research_mode;
  const pendingAlerts = dash.data?.alerts.by_status.no_validada ?? 0;
  const sysOk = health.data?.status === "ok";

  function toggleGroup(t: string) {
    const next = closed.includes(t) ? closed.filter((x) => x !== t) : [...closed, t];
    setClosed(next);
    try { localStorage.setItem("na_closed_groups", JSON.stringify(next)); } catch { /* opcional */ }
  }
  const nextTheme = THEMES[(THEMES.findIndex((t) => t.v === theme) + 1) % THEMES.length];
  const groups = MENU_GROUPS.filter((g) => !g.research || showResearch);

  return (
    <div className={`shell${collapsed ? " collapsed" : ""}`}>
      <header className="appbar">
        <button className="btn btn-ghost btn-icon menu-btn" onClick={() => setOpen((o) => !o)} aria-label="Abrir menú"><Icon name="menu" /></button>
        <a className="brand" href="#/inicio" aria-label="NEUROAMBIENTAL IA, inicio">
          <span className="brand-logo" aria-hidden>
            <svg viewBox="0 0 48 32" width="40" height="27"><path d="M2 30 L17 6 L26 19 L32 11 L46 30 Z" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinejoin="round" /><path d="M13 30 L22 17 L29 26" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" opacity=".6" /></svg>
          </span>
          <span className="brand-text">
            <span className="brand-title">NEUROAMBIENTAL IA</span>
            <span className="brand-sub">Inteligencia Ambiental y Territorial</span>
          </span>
        </a>
        <nav className="topnav desktop-only" aria-label="Secciones">
          {TOP_SECTIONS.map((s) => {
            const active = s.match.some((p) => route.startsWith(p));
            return (
              <a key={s.path} href={`#${s.path}`} className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
                <Icon name={s.icon} size={16} />{s.label}
              </a>
            );
          })}
        </nav>
        <div className="appbar-right">
          <div className="sys-pill desktop-only" title="Estado del servidor y de la base de datos local">
            <span className={`dot ${sysOk ? "ok" : health.data ? "warn" : ""}`} />
            <span><strong>{sysOk ? "Sistema activo" : health.data ? "Sistema degradado" : "Comprobando…"}</strong>
              <small>{now.toLocaleDateString("es-PE", { day: "2-digit", month: "short", year: "numeric" })} · {now.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" })}</small></span>
          </div>
          <button className="btn btn-ghost btn-icon" onClick={() => setTheme(nextTheme.v)} data-tip={`Cambiar a: ${nextTheme.label}`}
            aria-label={`Tema actual: ${theme}. Cambiar a ${nextTheme.label}`}>
            <Icon name={THEMES.find((t) => t.v === theme)?.icon ?? "moon"} />
          </button>
          <button className={`btn btn-icon ${perf ? "btn-green" : "btn-ghost"}`} onClick={() => setPerf(!perf)} aria-pressed={perf}
            data-tip={perf ? "Modo rendimiento: activado" : "Modo rendimiento: desactivado"} aria-label="Modo rendimiento"><Icon name="bolt" /></button>
          <span className="avatar" title={`${user.username} · ${user.role_key}`} aria-label={`Usuario ${user.username}, rol ${user.role_key}`}>
            {(user.full_name || user.username).slice(0, 1).toUpperCase()}
          </span>
          <button className="btn btn-ghost btn-icon" onClick={onLogout} aria-label="Salir" data-tip="Salir"><Icon name="logout" /></button>
        </div>
      </header>

      <div className="shell-body">
        <aside className={`sidebar${open ? " open" : ""}`} aria-label="Menú principal">
          <nav>
            {groups.map((g) => (
              <div key={g.title} className={`nav-group${closed.includes(g.title) ? " closed" : ""}`}>
                {g.title !== "Principal" && (
                  <button className="nav-group-btn" onClick={() => toggleGroup(g.title)} aria-expanded={!closed.includes(g.title)}>
                    <span className="nav-group-title">{g.title}</span><span className="nav-chevron"><Icon name="chevron" size={14} /></span>
                  </button>
                )}
                <ul className="nav">
                  {g.items.map((item) => {
                    const st = item.moduleKey ? status[item.moduleKey] : undefined;
                    const active = route.startsWith(item.path);
                    const badge = item.badge === "alertas" && pendingAlerts > 0 ? pendingAlerts : null;
                    return (
                      <li key={item.path}>
                        <a href={`#${item.path}`} className={active ? "active" : ""} onClick={() => setOpen(false)}
                          aria-current={active ? "page" : undefined} title={collapsed ? item.label : undefined}>
                          <Icon name={item.icon ?? "core"} />
                          <span className="nav-label">{item.label}</span>
                          {badge ? <span className="nav-badge" aria-label={`${badge} alertas sin validar`}>{badge}</span>
                            : st && g.research ? <span className="nav-dot" style={{ background: STATUS_COLOR[st] }} aria-label={`estado: ${st}`} /> : null}
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </nav>

          <div className="sidebar-foot">
            {canResearch && (
              <label className="research-card" title="Modo Analítica e Investigación: muestra el laboratorio y los módulos especializados. No concede permisos: el servidor verifica el rol en cada operación.">
                <Icon name="flask" size={22} />
                <span className="research-text">Modo<br />Investigación</span>
                <span className="switch"><input type="checkbox" checked={rs.research_mode} onChange={(e) => { setResearch(e.target.checked).catch(() => { /* el error se muestra en Configuración */ }); }} aria-label="Modo Analítica e Investigación" /></span>
              </label>
            )}
            <button className="collapse-btn desktop-only" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Expandir menú" : "Contraer menú"}>
              <Icon name={collapsed ? "expand" : "collapse"} />
            </button>
          </div>
        </aside>
        <div className={`scrim${open ? " show" : ""}`} onClick={() => setOpen(false)} />
        <div className="main">
          <div className="context-bar">
            <span className="topbar-title">{current?.label ?? "NEUROAMBIENTAL IA"}</span>
            <span className="small muted">Alertas y predicciones experimentales: no son avisos oficiales.</span>
          </div>
          <main className="content">{children}</main>
        </div>
      </div>
      <FloatingAssistant route={route} />
    </div>
  );
}
