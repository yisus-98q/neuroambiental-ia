/** Navegación: secciones superiores, menú lateral corto y herramientas avanzadas (Modo Investigación).
 *  Ninguna ruta se elimina: los módulos especializados siguen accesibles; solo se agrupan. */
export interface MenuItem { path: string; label: string; moduleKey?: string; icon?: string; badge?: "alertas" }
export interface MenuGroup { title: string; items: MenuItem[]; research?: boolean }

/** Navegación superior (cabecera). `match` = rutas que activan la sección. */
export const TOP_SECTIONS: { label: string; path: string; icon: string; match: string[] }[] = [
  { label: "Dashboard", path: "/inicio", icon: "chart", match: ["/inicio"] },
  { label: "Mapas", path: "/mapa", icon: "map", match: ["/mapa"] },
  { label: "Análisis", path: "/modulo/neuroprediction", icon: "activity",
    match: ["/modulo/neuroprediction", "/modulo/disasters", "/modulo/environmental", "/modulo/terrain", "/modulo/neurogeo"] },
  { label: "Laboratorio", path: "/lab", icon: "flask",
    match: ["/lab", "/neurotraining", "/modulo/validation", "/modulo/neuro3d", "/simulador", "/escenarios", "/neurosim", "/neurocore"] },
  { label: "Informes", path: "/informes", icon: "report", match: ["/informes"] },
  { label: "Configuración", path: "/configuracion", icon: "settings", match: ["/configuracion"] },
];

export const MENU_GROUPS: MenuGroup[] = [
  { title: "Principal", items: [
    { path: "/inicio", icon: "home", label: "Inicio" },
    { path: "/mapa", icon: "map", label: "Mapas" },
    { path: "/neurodata", icon: "data", label: "Datos", moduleKey: "neurodata" },
    { path: "/modulo/neurovision", icon: "eye", label: "Detección", moduleKey: "neurovision" },
    { path: "/simulador", icon: "terrain", label: "Simulaciones", moduleKey: "simulator" },
    { path: "/escenarios", icon: "cube", label: "Escenarios 3D" },
    { path: "/alertas", icon: "alert", label: "Alertas", moduleKey: "alerts", badge: "alertas" },
    { path: "/informes", icon: "report", label: "Informes" },
    { path: "/neurovoice", icon: "mic", label: "IA Voice", moduleKey: "neurovoice" },
  ] },
  { title: "Laboratorio", research: true, items: [
    { path: "/lab", icon: "flask", label: "NEURO LAB" },
    { path: "/neurotraining", icon: "brain", label: "Entrenamiento", moduleKey: "neurotraining" },
    { path: "/modulo/validation", icon: "check", label: "Validación científica", moduleKey: "validation" },
    { path: "/modulo/neuroprediction", icon: "chart", label: "NEURO PREDICTION", moduleKey: "neuroprediction" },
    { path: "/modulo/neuro3d", icon: "cube", label: "NEURO 3D LAB", moduleKey: "neuro3d" },
    { path: "/neurosim", icon: "terrain", label: "Mundo territorial", moduleKey: "neurosim" },
    { path: "/neurocore", icon: "core", label: "NEUROCORE IA" },
  ] },
  { title: "Módulos especializados", research: true, items: [
    { path: "/modulo/terrain", icon: "terrain", label: "NEUROTERRAIN", moduleKey: "terrain" },
    { path: "/modulo/neurogeo", icon: "geo", label: "NEUROGEO", moduleKey: "neurogeo" },
    { path: "/modulo/disasters", icon: "disaster", label: "NEURODISASTER", moduleKey: "disasters" },
    { path: "/modulo/environmental", icon: "leaf", label: "NEUROENVIRONMENT", moduleKey: "environmental" },
    { path: "/modulo/mining", icon: "mining", label: "NEUROMINING", moduleKey: "mining" },
    { path: "/modulo/neuroindustrial", icon: "factory", label: "NEUROINDUSTRIAL", moduleKey: "neuroindustrial" },
    { path: "/modulo/construction", icon: "build", label: "NEUROCONSTRUCTION", moduleKey: "construction" },
    { path: "/modulo/biodiversity", icon: "paw", label: "Fauna y flora", moduleKey: "biodiversity" },
  ] },
  { title: "Sistema", items: [
    { path: "/configuracion", icon: "settings", label: "Configuración" },
  ] },
];

export const MENU: MenuItem[] = MENU_GROUPS.flatMap((g) => g.items);

export const STATUS_LABEL: Record<string, string> = {
  operativo: "Operativo",
  parcial: "Parcial",
  en_desarrollo: "En desarrollo",
};
