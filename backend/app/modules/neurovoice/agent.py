"""NEUROVOICE · Agente: entiende una orden en español, elige una herramienta y la ejecuta (o pide confirmación).

Cerebro: red neuronal LOCAL (perceptrón multicapa de scikit-learn sobre n-gramas de caracteres), entrenada con
las frases de ejemplo de cada herramienta. Sin internet, sin costo y sin enviar datos fuera del equipo.
- Lo que solo consulta o navega se ejecuta directamente.
- Lo que modifica algo (sincronizar, crear notas, cambiar el modo) exige CONFIRMACIÓN explícita del usuario.
- Cada herramienta declara el rol mínimo; el permiso se verifica aquí, en el servidor.
- Si la red no está segura, NO actúa: responde el asistente de consultas existente.
El proveedor del «cerebro» es intercambiable (contracts.py): un LLM externo solo se usará con autorización.
"""
from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import ROLE_LEVELS
from app.models import AIModel, Alert, DataRecord, Run, User

CONFIDENCE_MIN = 0.55


def norm(text: str) -> str:
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]", " ", t)).strip()


# ───────────── Secciones para navegar ─────────────
SECTIONS: list[tuple[str, str, tuple[str, ...]]] = [
    ("/mapa", "el mapa territorial", ("mapa", "mapas", "territorial", "territorio")),
    ("/alertas", "el centro de alertas", ("alerta", "alertas", "avisos")),
    ("/neurodata", "NEURODATA (datos)", ("datos", "dato", "neurodata", "datasets", "dataset", "cargar archivo")),
    ("/lab", "NEURO LAB", ("laboratorio", "lab", "neuro lab", "neurolab", "investigacion")),
    ("/escenarios", "el laboratorio de escenarios 3D", ("escenarios", "ciudad sintetica", "catastrofes", "laboratorio de escenarios")),
    ("/simulador", "el simulador 3D", ("simulador", "simulacion", "simulaciones", "3d", "rocas", "rockfall")),
    ("/configuracion", "Configuración", ("configuracion", "ajustes", "opciones", "preferencias")),
    ("/informes", "los informes", ("informe", "informes", "reporte", "reportes")),
    ("/neurotraining", "el centro de entrenamiento", ("entrenamiento", "entrenar", "training", "modelos de ia")),
    ("/modulo/neurovision", "NEUROVISION (detección)", ("deteccion", "vision", "neurovision", "imagenes")),
    ("/modulo/validation", "la validación científica", ("validacion", "validar")),
    ("/neurocore", "NEUROCORE", ("neurocore", "nucleo")),
    ("/neurovoice", "NEUROVOICE", ("neurovoice", "voz", "asistente de voz")),
    ("/inicio", "el inicio", ("inicio", "dashboard", "panel", "principal", "home", "tablero")),
]


def find_section(text: str) -> tuple[str, str] | None:
    t = f" {norm(text)} "
    best: tuple[int, str, str] | None = None
    for route, label, words in SECTIONS:
        for w in words:
            if f" {w} " in t and (best is None or len(w) > best[0]):
                best = (len(w), route, label)
    return (best[1], best[2]) if best else None


# ───────────── Herramientas ─────────────
@dataclass
class Result:
    reply: str
    action: dict | None = None          # instrucción para la interfaz (p. ej. navegar)
    data: dict | None = None


@dataclass
class Tool:
    key: str
    description: str
    examples: list[str]
    min_role: str = "lector"
    confirm: bool = False               # True = modifica algo: requiere confirmación
    run: Callable[[Session, User, dict], Result] | None = None
    args: Callable[[str], dict] = field(default=lambda text: {})
    needs_ctx: bool = False             # True = recibe el contexto de la conversación en args["_ctx"] (y puede modificarlo)


def _navegar_args(text: str) -> dict:
    s = find_section(text)
    return {"ruta": s[0], "destino": s[1]} if s else {}


def _navegar(db: Session, user: User, a: dict) -> Result:
    if not a.get("ruta"):
        return Result("¿A qué sección quiere ir? Puedo abrir el mapa, las alertas, los datos, NEURO LAB, el simulador, "
                      "los informes o la configuración.")
    return Result(f"Abriendo {a['destino']}.", action={"tipo": "navegar", "ruta": a["ruta"]})


def _resumen(db: Session, user: User, a: dict) -> Result:
    datos = db.scalar(select(func.count()).select_from(DataRecord)) or 0
    sim = db.scalar(select(func.count()).select_from(DataRecord).where(DataRecord.is_simulated.is_(True))) or 0
    alertas = db.scalar(select(func.count()).select_from(Alert)) or 0
    sin_validar = db.scalar(select(func.count()).select_from(Alert).where(Alert.validation_status == "no_validada")) or 0
    modelos = db.scalar(select(func.count()).select_from(AIModel)) or 0
    runs = db.scalar(select(func.count()).select_from(Run)) or 0
    d = {"registros": datos, "simulados": sim, "alertas": alertas, "sin_validar": sin_validar, "modelos": modelos, "ejecuciones": runs}
    return Result(f"Resumen del sistema: {datos} registros de datos ({datos - sim} reales y {sim} simulados), "
                  f"{alertas} alertas experimentales ({sin_validar} sin validar), {modelos} modelos registrados "
                  f"y {runs} ejecuciones.", data=d)


def _alertas(db: Session, user: User, a: dict) -> Result:
    rows = db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(5)).all()
    if not rows:
        return Result("No hay alertas registradas. Recuerde que las alertas del sistema son experimentales.",
                      action={"tipo": "navegar", "ruta": "/alertas"})
    items = "; ".join(f"{r.title} (nivel {r.level}, {r.validation_status.replace('_', ' ')})" for r in rows)
    return Result(f"Últimas alertas experimentales: {items}.", action={"tipo": "navegar", "ruta": "/alertas"})


def _recursos(db: Session, user: User, a: dict) -> Result:
    from app.core import hardware, jobs
    s = hardware.snapshot()
    job = jobs.current()
    trabajo = f"Trabajo en curso: {job['nombre']}." if job else "No hay trabajos pesados en curso."
    return Result(f"El equipo usa el perfil {s['perfil']['name']}: {s['ram_disponible_gb']} GB de RAM libre de "
                  f"{s['ram_total_gb']} GB y {s['cpu_hilos']} hilos de CPU. {trabajo}", data=s)


def _modelos(db: Session, user: User, a: dict) -> Result:
    rows = db.scalars(select(AIModel).order_by(AIModel.created_at.desc()).limit(5)).all()
    if not rows:
        return Result("No hay modelos registrados todavía. Se entrenan en el centro de entrenamiento.")
    items = "; ".join(f"{m.name} ({m.status})" for m in rows)
    return Result(f"Modelos registrados: {items}. Ninguno se considera validado sin evidencia y aprobación.")


def _ejecuciones(db: Session, user: User, a: dict) -> Result:
    rows = db.scalars(select(Run).order_by(Run.started_at.desc()).limit(5)).all()
    if not rows:
        return Result("No hay ejecuciones registradas.")
    items = "; ".join(f"{r.run_type.replace('_', ' ')} en {r.module_key} ({r.status})" for r in rows)
    return Result(f"Últimas ejecuciones: {items}.")


def _supabase_estado(db: Session, user: User, a: dict) -> Result:
    from app.integrations.supabase.client import check_config
    c = check_config()
    if not c.configured:
        return Result("Supabase no está configurado en este equipo: la plataforma funciona solo en local.")
    return Result(f"Supabase está configurado ({c.host}) y la configuración es {'válida' if c.valid else 'inválida'}. "
                  "Puede sincronizar desde Configuración o pidiéndomelo.")


def _sincronizar(db: Session, user: User, a: dict) -> Result:
    from app.core import jobs
    from app.integrations.supabase import client as sb
    from app.integrations.supabase import sync as sb_sync
    from app.core.audit import audit
    c = sb.get_client()
    if c is None:
        return Result("No puedo sincronizar: Supabase no está configurado o la clave no es válida.")
    try:
        with jobs.exclusive("Sincronización con Supabase (NEUROVOICE)", estimate_mb=60):
            r = sb_sync.run_sync(db, c, triggered_by=user.id)
    except jobs.Busy:
        return Result("Ya hay un trabajo pesado en curso. Inténtelo cuando termine.")
    except Exception as exc:  # noqa: BLE001 - se informa, no se oculta
        audit(db, "supabase_sync", user_id=user.id, success=False, details={"via": "neurovoice", "error": str(exc)[:200]})
        return Result(f"La sincronización falló: {str(exc)[:200]}")
    audit(db, "supabase_sync", user_id=user.id, details={"via": "neurovoice", "total": r["total"]})
    return Result(f"Sincronización terminada: {r['total']} filas enviadas a Supabase.", data=r)


def _nota_args(text: str) -> dict:
    m = re.search(r"(?:nota|anota|apunta|registra|guarda)\w*\s*(?:que|:|de que)?\s*(.+)", text, flags=re.I)
    body = (m.group(1) if m else text).strip()
    return {"texto": body[:2000]}


def _nota(db: Session, user: User, a: dict) -> Result:
    from app.core.audit import audit
    from app.models.voice import VoiceNote
    texto = (a.get("texto") or "").strip()
    if not texto:
        return Result("¿Qué quiere que anote?")
    n = VoiceNote(user_id=user.id, title=texto[:60], body=texto)
    db.add(n)
    db.flush()
    audit(db, "voice_note_crear", user_id=user.id, target_type="voice_note", target_id=n.id,
          details={"via": "neurovoice_agente"}, commit=False)
    db.commit()
    return Result(f"Nota guardada: «{texto[:80]}».", data={"id": n.id})


def _modo_args(text: str) -> dict:
    t = norm(text)
    return {"activar": not re.search(r"\b(desactiva|apaga|quita|sal|salir|deshabilita|cierra)", t)}


def _modo(db: Session, user: User, a: dict) -> Result:
    from app.core import research
    from app.core.audit import audit
    on = bool(a.get("activar", True))
    try:
        research.set_mode(db, user, on, by=user)
    except PermissionError as exc:
        return Result(str(exc))
    audit(db, "modo_investigacion", user_id=user.id, target_type="user", target_id=user.id, commit=False,
          details={"activo": on, "via": "neurovoice"})
    db.commit()
    return Result("Modo Analítica e Investigación " + ("activado." if on else "desactivado."),
                  action={"tipo": "recargar_modo"})


def _ayuda(db: Session, user: User, a: dict) -> Result:
    return Result("Puedo abrir secciones (por ejemplo «abre el mapa»), darle un resumen del sistema, mostrar las últimas "
                  "alertas, modelos o ejecuciones, informar de los recursos del equipo y del estado de Supabase. "
                  "Con su confirmación también puedo sincronizar con Supabase, guardar notas y activar o desactivar el "
                  "Modo Investigación. Para preguntas sobre los módulos, pregúnteme directamente.")


def _saludo(db: Session, user: User, a: dict) -> Result:
    return Result(f"Hola, {user.full_name or user.username}. Soy NEUROVOICE. ¿Qué necesita? Puede decir «ayuda» para ver lo que sé hacer.")


PRESENTACION = (
    "Hola, soy NEURO, la inteligencia artificial de NEUROAMBIENTAL IA, el proyecto final de Jesús Ramírez Valverde. "
    "Ayudo a analizar el territorio de Huaraz y del Callejón de Huaylas: puedo abrir el mapa y el laboratorio 3D, "
    "preparar simulaciones de caída de rocas, consultar los datos y los experimentos, y ejecutar automatizaciones en n8n. "
    "Entiendo órdenes en español y pido confirmación antes de cambiar algo. Funciono en esta computadora. "
    "Y trabajo con honestidad científica: mis simulaciones son escenarios hipotéticos, no predicciones.")


def _presentarse(db: Session, user: User, a: dict) -> Result:
    return Result(PRESENTACION)


TOOLS: dict[str, Tool] = {t.key: t for t in [
    Tool("presentarse", "Presentarse", [
        "presentate", "quien eres", "que eres", "presentate ante el jurado", "presentate por favor",
        "dinos quien eres", "como te llamas", "cuentanos que haces"], run=_presentarse),
    Tool("navegar", "Abrir una sección de la plataforma", [
        "abre el mapa", "llevame al mapa territorial", "muestrame el mapa", "ve a alertas", "abre el centro de alertas",
        "quiero ver los datos", "abre neurodata", "ir al laboratorio", "abre neuro lab", "abre el simulador",
        "llevame a la configuracion", "abre los informes", "ve al inicio", "vuelve al dashboard", "ir al panel principal",
        "abre el entrenamiento", "muestrame la seccion de deteccion", "abre la validacion", "navega a simulaciones",
        "entra a configuracion", "pasa a la pagina de informes", "abre la pagina de datos", "quiero ir al mapa", "ensename el simulador", "ensename el mapa", "muestrame el simulador 3d",
        "llevame a neurocore", "muestra la pantalla de alertas"], run=_navegar, args=_navegar_args),
    Tool("resumen_sistema", "Resumen con cifras reales", [
        "dame un resumen", "resumen del sistema", "como esta el sistema", "cuentame el estado general",
        "que hay en la plataforma", "dame las cifras generales", "resumeme todo", "estado general del sistema",
        "cuantas cosas hay registradas", "informe rapido del sistema", "que novedades hay", "situacion actual"],
        run=_resumen),
    Tool("listar_alertas", "Últimas alertas experimentales", [
        "cuales son las ultimas alertas", "hay alertas", "lee las alertas", "dime las alertas recientes",
        "que alertas tenemos", "alertas pendientes", "hay alguna alerta nueva", "listar alertas",
        "que alertas hay sin validar", "ultimas alertas experimentales", "revisa las alertas"], run=_alertas),
    Tool("estado_recursos", "RAM, CPU y trabajo en curso", [
        "cuanta memoria queda", "como esta la ram", "recursos del equipo", "cuanta cpu tengo", "estado del hardware",
        "hay algun proceso corriendo", "el equipo esta ocupado", "memoria disponible", "rendimiento del computador",
        "que trabajo esta en curso", "uso de memoria"], run=_recursos),
    Tool("listar_modelos", "Modelos registrados", [
        "que modelos hay", "lista los modelos", "modelos entrenados", "muestrame los modelos de ia",
        "cuales son los modelos registrados", "hay modelos validados", "estado de los modelos", "registro de modelos"],
        min_role="analista", run=_modelos),
    Tool("ultimas_ejecuciones", "Últimas ejecuciones y experimentos", [
        "ultimas ejecuciones", "que se ejecuto recientemente", "historial de ejecuciones", "ultimos experimentos",
        "que procesos se corrieron", "muestra las ultimas corridas", "ultimos entrenamientos realizados",
        "que simulaciones se hicieron"], min_role="analista", run=_ejecuciones),
    Tool("estado_supabase", "Estado de la conexión con Supabase", [
        "como esta supabase", "esta conectado supabase", "estado de la nube", "supabase funciona",
        "esta configurada la base en la nube", "estado de la replica central"], min_role="analista", run=_supabase_estado),
    Tool("sincronizar_supabase", "Enviar la base local a Supabase", [
        "sincroniza con supabase", "sube los datos a supabase", "sincroniza la base", "respalda en la nube",
        "envia la base a supabase", "actualiza supabase", "haz la sincronizacion", "sincronizar ahora",
        "manda los datos a la nube"], min_role="admin", confirm=True, run=_sincronizar),
    Tool("crear_nota", "Guardar una nota de investigación", [
        "anota que la ladera tiene grietas", "toma nota de que llovio fuerte", "guarda una nota",
        "apunta que el sensor fallo", "registra una nota de campo", "crea una nota", "anota esto",
        "nota que hay deslizamiento en la quebrada", "apunta que revisar el modelo manana",
        "guarda esta observacion"], confirm=True, run=_nota, args=_nota_args),
    Tool("modo_investigacion", "Activar o desactivar el Modo Investigación", [
        "activa el modo investigacion", "activa el modo analitica", "desactiva el modo investigacion",
        "entra en modo investigador", "apaga el modo investigacion", "habilita el laboratorio",
        "quiero el modo analitica e investigacion", "sal del modo investigacion"],
        min_role="analista", confirm=True, run=_modo, args=_modo_args),
    Tool("ayuda", "Qué puede hacer el agente", [
        "ayuda", "que puedes hacer", "que sabes hacer", "como te uso", "que funciones tienes", "en que me ayudas",
        "que comandos entiendes", "dime tus capacidades"], run=_ayuda),
    Tool("saludo", "Saludo", [
        "hola", "buenos dias", "buenas tardes", "buenas noches", "hola neurovoice", "que tal", "hey", "saludos"],
        run=_saludo),
    # Preguntas de conocimiento sobre módulos y datos: las responde el asistente de consultas existente.
    Tool("consulta_general", "Pregunta sobre módulos o datos (asistente de consultas)", [
        "que es neurodisaster", "explicame el simulador", "cuantos datos hay en neurodata", "que hace neurovision",
        "como funciona la caida de rocas", "que significa ndvi", "explicame esto", "que limitaciones tiene el modelo",
        "por que no esta validado", "que es un escenario hipotetico", "como se calcula la energia",
        "de donde vienen los datos", "que es el dem", "explica la validacion espacial", "que es neuroterrain",
        "cuantas simulaciones hay"]),
]}


# ───────────── Red neuronal de intenciones ─────────────
class IntentNet:
    """TF-IDF de n-gramas de caracteres + perceptrón multicapa. Se entrena en memoria la primera vez (< 1 s)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pipe = None
        self.classes: list[str] = []
        self.n_examples = 0

    def _train(self) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.neural_network import MLPClassifier
        from sklearn.pipeline import make_pipeline
        X, y = [], []
        for t in TOOLS.values():
            for e in t.examples:
                X.append(norm(e))
                y.append(t.key)
        pipe = make_pipeline(
            TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True),
            MLPClassifier(hidden_layer_sizes=(96,), activation="relu", max_iter=800, random_state=7, alpha=1e-3),
        )
        pipe.fit(X, y)
        self._pipe, self.classes, self.n_examples = pipe, list(pipe.classes_), len(X)

    def predict(self, text: str) -> tuple[str, float, list[tuple[str, float]]]:
        with self._lock:
            if self._pipe is None:
                self._train()
        proba = self._pipe.predict_proba([norm(text)])[0]
        ranked = sorted(zip(self.classes, proba, strict=True), key=lambda kv: kv[1], reverse=True)
        return ranked[0][0], float(ranked[0][1]), [(k, round(float(p), 3)) for k, p in ranked[:3]]


NET = IntentNet()


def allowed(user: User, tool: Tool) -> bool:
    return ROLE_LEVELS.get(user.role_key, 0) >= ROLE_LEVELS[tool.min_role]


def _confirm_text(tool: Tool, args: dict) -> str:
    if tool.key == "crear_nota":
        return f"¿Guardo esta nota? «{args.get('texto', '')[:120]}»"
    if tool.key == "modo_investigacion":
        return f"¿{'Activo' if args.get('activar', True) else 'Desactivo'} el Modo Analítica e Investigación?"
    if tool.key == "n8n_ejecutar":
        return (f"¿Ejecuto en n8n el workflow «{args.get('nombre')}»?" if args.get("nombre")
                else "No identifico el workflow en el registro. ¿Continúo para que se lo indique?")
    if tool.key == "olvidar":
        return "¿Borro TODA su memoria de proyecto?" if args.get("todo") else f"¿Olvido lo que coincida con «{args.get('texto', '')}»?"
    if tool.key == "sincronizar_supabase":
        return "¿Envío la base local a Supabase? No se borra nada; se actualizan las filas existentes."
    return f"¿Confirma: {tool.description.lower()}?"




# ───────────── Herramientas de NEURO AGENT CORE (sistema, datos, 3D) ─────────────
_STOP = set("el la los las de del en a al y o un una unos unas para por con que me mi mis su sus es son hay "
            "revisa busca buscar muestra muestrame dime cuales cual disponibles disponible datos datasets dataset "
            "registrados sobre neuro".split())
_TOPIC_HINTS = {
    "caida de rocas": ("roca", "rockfall", "caida", "dem", "1100", "inventario", "glo30", "obstacul"),
    "deslizamiento": ("desliz", "landslide", "inventario", "movimiento", "masa"),
    "huayco": ("huayco", "flujo", "debris", "aluvion", "lahar"),
    "vegetacion": ("ndvi", "vegetacion", "sentinel", "cobertura", "worldcover"),
    "terreno": ("dem", "glo30", "pendiente", "terreno", "elevacion", "copernicus"),
}


def _datasets_args(text: str) -> dict:
    t = norm(text)
    for topic, hints in _TOPIC_HINTS.items():
        if any(w in t for w in topic.split()) or any(h in t for h in hints):
            return {"tema": topic, "claves": list(hints)}
    words = [w for w in t.split() if w not in _STOP and len(w) > 2]
    return {"tema": " ".join(words) or "todos", "claves": words}


def _buscar_datasets(db: Session, user: User, a: dict) -> Result:
    from sqlalchemy import or_
    from app.models import Source
    claves = a.get("claves") or []
    stmt = select(DataRecord).order_by(DataRecord.received_at.desc())
    if claves:
        conds = []
        for k in claves:
            like = f"%{k}%"
            conds += [DataRecord.title.ilike(like), DataRecord.data_type.ilike(like), DataRecord.provenance.ilike(like)]
        stmt = stmt.where(or_(*conds))
    rows = db.scalars(stmt.limit(8)).all()
    if not rows:
        return Result(f"No encontré datasets registrados sobre «{a.get('tema')}». NEURODATA solo contiene lo que se ha "
                      "cargado o descargado con autorización; no invento datos.", data={"total": 0})
    srcs = {s.id: s for s in db.scalars(select(Source))}
    items = []
    for r in rows:
        src = srcs.get(r.source_id)
        items.append(f"{r.title or r.data_type} ({r.data_type}, {'simulado' if r.is_simulated else 'real'}, "
                     f"fuente: {src.name if src else '—'}, licencia: {src.license if src else '—'})")
    return Result(f"Datasets sobre «{a.get('tema')}» ({len(rows)}): " + "; ".join(items) + ".",
                  action={"tipo": "navegar", "ruta": "/neurodata"}, data={"total": len(rows), "ids": [r.id for r in rows]})


def _estado_modulos(db: Session, user: User, a: dict) -> Result:
    from app.neurocore.registry import registry
    mods = registry.all()
    by: dict[str, list[str]] = {}
    for m in mods:
        by.setdefault(m.status.value, []).append(m.name)
    parts = [f"{len(v)} {k.replace('_', ' ')} ({', '.join(v)})" for k, v in by.items()]
    return Result(f"Hay {len(mods)} módulos registrados en NEUROCORE: " + "; ".join(parts) + ". "
                  "El estado se calcula con las capacidades realmente implementadas.",
                  data={k: len(v) for k, v in by.items()})


def _preparar_simulacion(db: Session, user: User, a: dict) -> Result:
    from app.models.simulator import SimScenario
    dems = db.scalars(select(DataRecord).where(DataRecord.data_type.ilike("raster_dem%"))
                      .order_by(DataRecord.received_at.desc()).limit(3)).all()
    last = db.scalars(select(SimScenario).order_by(SimScenario.created_at.desc()).limit(1)).first()
    if not dems:
        return Result("No puedo preparar la simulación: no hay ningún DEM registrado en NEURODATA. "
                      "Hace falta un modelo de elevación (por ejemplo Copernicus GLO-30) del área.",
                      data={"faltan": ["dem"]})
    dem_txt = ", ".join(d.title or d.id[:8] for d in dems)
    esc = (f"El último escenario es «{last.name}» (versión {last.version}, {last.n_trajectories} trayectorias, "
           f"modo {last.mode}, estado {last.status}).") if last else "Aún no hay escenarios guardados."
    return Result(f"Preparado: DEM disponibles: {dem_txt}. {esc} Para ejecutarla elija el punto de inicio en el "
                  "simulador; los parámetros sin calibrar se marcarán como ESCENARIO NO CALIBRADO. "
                  "No ejecuto la simulación sin que usted la inicie.",
                  action={"tipo": "navegar", "ruta": "/simulador"},
                  data={"dems": [d.id for d in dems], "ultimo_escenario": last.id if last else None})


def _explicar_simulacion(db: Session, user: User, a: dict) -> Result:
    from app.modules.neurovoice.service import build_reply
    from app.neurocore.registry import registry
    run = db.scalars(select(Run).where(Run.module_key == "simulator").order_by(Run.started_at.desc()).limit(1)).first()
    if run is None:
        return Result("No hay simulaciones ejecutadas que explicar todavía.")
    reply, _ = build_reply(db, a.get("texto") or "explícame los resultados", registry,
                           last_module="simulator", context_ref=run.id)
    return Result(reply, data={"run_id": run.id})


TOOLS.update({t.key: t for t in [
    Tool("estado_modulos", "Estado de los módulos de NEUROCORE", [
        "que modulos estan disponibles", "estado de los modulos", "revisa el estado del sistema y los modulos",
        "cuales modulos funcionan", "que modulos estan operativos", "lista los modulos", "modulos en desarrollo",
        "dime que modulos hay"], run=_estado_modulos),
    Tool("buscar_datasets", "Buscar datasets registrados en NEURODATA", [
        "busca datasets de caida de rocas", "revisa los datasets disponibles para caida de rocas",
        "que datos hay de deslizamientos", "busca datos de terreno", "hay datasets de vegetacion",
        "que dem tenemos", "busca los datos de huaycos", "datasets disponibles sobre inventario",
        "encuentra datos de ndvi", "que datos geoespaciales tenemos"], run=_buscar_datasets, args=_datasets_args),
    Tool("preparar_simulacion", "Preparar una simulación de caída de rocas (no la ejecuta)", [
        "prepara una simulacion de caida de rocas", "configura una simulacion", "prepara el simulador",
        "quiero simular una caida de rocas", "arma un escenario de rockfall", "prepara un escenario de simulacion",
        "alista una simulacion en el terreno"], min_role="analista", run=_preparar_simulacion),
    Tool("explicar_simulacion", "Explicar los resultados de la última simulación", [
        "explicame los resultados de esta simulacion", "que resulto en la simulacion", "explica la simulacion",
        "como salio la ultima simulacion", "interpreta los resultados del simulador", "que alcance tuvieron las rocas"],
        run=_explicar_simulacion, args=lambda text: {"texto": text}),
]})


# ───────────── Herramientas de automatización (n8n, opcional) ─────────────
def _n8n_estado(db: Session, user: User, a: dict) -> Result:
    from app.integrations.n8n import engine
    st = engine.status()
    if not st["configurado"]:
        return Result("n8n no está configurado (N8N_URL en el .env del backend). NEURO sigue funcionando con sus "
                      f"herramientas internas. Hay {st['workflows_registrados']} workflows registrados, ninguno ejecutable sin n8n.")
    if not st["conectado"] and not st["clave_api"]:
        # sin clave API no se puede consultar n8n, pero los workflows se ejecutan igual por webhook
        return Result(f"n8n está configurado: puedo ejecutar sus {st['workflows_activos']} workflows activos. Sin clave de API "
                      "no puedo consultar su estado interno.", data=st)
    if not st["conectado"]:
        return Result(f"n8n está configurado pero no responde: {st['error']}", data=st)
    return Result(f"n8n está conectado. Workflows registrados: {st['workflows_registrados']}, activos: {st['workflows_activos']}.", data=st)


def _n8n_listar(db: Session, user: User, a: dict) -> Result:
    from app.integrations.n8n import engine
    wfs = engine.registry()
    items = "; ".join(f"{w.nombre} [{w.id}] ({'activo' if w.activo else 'inactivo'}, rol {w.rol_minimo})" for w in wfs)
    return Result(f"Automatizaciones registradas: {items}. Solo ejecuto workflows de este registro.",
                  data={"workflows": [w.id for w in wfs]})


def _n8n_args(text: str) -> dict:
    from app.integrations.n8n import engine
    w = engine.find(norm(text))
    return {"workflow_id": w.id if w else None, "nombre": w.nombre if w else None,
            "parametros": {"mensaje": text[:300]} if w and "mensaje" in w.parametros else {}}


def _n8n_ejecutar(db: Session, user: User, a: dict) -> Result:
    from app.core.audit import audit
    from app.integrations.n8n import engine
    w = engine.find(a["workflow_id"]) if a.get("workflow_id") else None
    if w is None:
        return Result("No encontré esa automatización en el registro, así que no la ejecuto. Pídame «lista las automatizaciones».")
    try:
        r = engine.execute(w, a.get("parametros") or {}, user)
    except engine.AutomationError as exc:
        audit(db, "n8n_ejecutar", user_id=user.id, target_type="workflow", target_id=w.id, success=False,
              details={"motivo": str(exc)[:200], "via": "neurovoice"})
        return Result(str(exc))
    audit(db, "n8n_ejecutar", user_id=user.id, target_type="workflow", target_id=w.id, details={"http": r["http"], "via": "neurovoice"})
    resp = r.get("respuesta") if isinstance(r.get("respuesta"), dict) else {}
    detalle = f" n8n responde: «{resp['eco']}»." if resp.get("eco") else (" n8n confirmó la recepción." if resp.get("ok") else "")
    return Result(f"Workflow «{w.nombre}» ejecutado en n8n (HTTP {r['http']}).{detalle}", data=r)


TOOLS.update({t.key: t for t in [
    Tool("n8n_estado", "Estado de la conexión con n8n", [
        "revisa si n8n esta conectado", "esta conectado n8n", "estado de n8n", "como esta la automatizacion",
        "n8n funciona", "estado del motor de automatizacion"], min_role="analista", run=_n8n_estado),
    Tool("n8n_listar", "Automatizaciones (workflows) registradas", [
        "muestrame las automatizaciones disponibles", "que workflows hay", "lista las automatizaciones",
        "que flujos de n8n tenemos", "automatizaciones registradas", "que workflows puedo ejecutar"],
        min_role="analista", run=_n8n_listar),
    Tool("n8n_ejecutar", "Ejecutar un workflow registrado de n8n", [
        "ejecuta el workflow de prueba", "lanza la automatizacion de prueba", "corre el flujo de n8n",
        "ejecuta la automatizacion de datasets", "dispara el workflow", "inicia la automatizacion"],
        min_role="analista", confirm=True, run=_n8n_ejecutar, args=_n8n_args),
]})


# ───────────── Experiment Manager ─────────────
def _campanas(db: Session, user: User, a: dict) -> Result:
    from app.models.campaign import ExperimentCampaign
    rows = db.scalars(select(ExperimentCampaign).order_by(ExperimentCampaign.created_at.desc()).limit(5)).all()
    if not rows:
        return Result("No hay campañas de experimentos. Se crean en NEURO LAB › Experiment Manager.",
                      action={"tipo": "navegar", "ruta": "/lab/experimentos"})
    items = "; ".join(f"«{c.name}» {c.status}: {c.done + c.failed}/{len(c.plan)} ({c.failed} fallidos)" for c in rows)
    return Result(f"Campañas: {items}.", action={"tipo": "navegar", "ruta": "/lab/experimentos"})


TOOLS["estado_campanas"] = Tool("estado_campanas", "Progreso de las campañas de experimentos", [
    "como va la campana", "estado de los experimentos", "cuantos experimentos van", "progreso de la campana de entrenamiento",
    "como van los entrenamientos", "revisa las campanas de experimentos", "termino la campana"],
    min_role="analista", run=_campanas)


# ───────────── NEURO MEMORY (memoria de proyecto por usuario) ─────────────
_SECRET_LIKE = re.compile(r"(sb_secret_|sk-[a-z0-9]|api[_ ]?key|contrase|password|clave secreta|token|eyJhbGci)", re.I)
MEMORY_MAX = 200
MEMORY_RECALL = 30        # notas que se leen al consultar la memoria


def _recordar_args(text: str) -> dict:
    m = re.search(r"(?:recuerda|memoriza|ten en cuenta|no olvides)\w*\s*(?:que|:)?\s*(.+)", text, flags=re.I)
    return {"texto": (m.group(1) if m else text).strip()[:500]}


def _recordar(db: Session, user: User, a: dict) -> Result:
    from app.models.agent_memory import AgentMemory
    texto = (a.get("texto") or "").strip()
    if not texto:
        return Result("¿Qué quiere que recuerde?")
    if _SECRET_LIKE.search(texto):
        return Result("No guardo claves, contraseñas ni tokens en la memoria. Use el archivo .env del servidor.")
    n = db.scalar(select(func.count()).select_from(AgentMemory).where(AgentMemory.user_id == user.id)) or 0
    if n >= MEMORY_MAX:
        return Result(f"La memoria tiene el máximo de {MEMORY_MAX} notas. Pídame que olvide alguna.")
    db.add(AgentMemory(user_id=user.id, text=texto, origin="agente"))
    db.commit()
    return Result(f"Lo recordaré: «{texto[:200]}».")


def _memoria(db: Session, user: User, a: dict) -> Result:
    from app.models.agent_memory import AgentMemory
    rows = db.scalars(select(AgentMemory).where(AgentMemory.user_id == user.id)
                      .order_by(AgentMemory.created_at.desc()).limit(MEMORY_RECALL)).all()
    if not rows:
        return Result("No tengo nada guardado en su memoria de proyecto.")
    return Result("Recuerdo: " + "; ".join(f"«{r.text[:300]}»" for r in rows) + ".", data={"n": len(rows)})


def _olvidar_args(text: str) -> dict:
    m = re.search(r"(?:olvida|borra|elimina)\w*\s*(?:lo de|la nota|el recuerdo|que)?\s*(.*)", text, flags=re.I)
    q = (m.group(1) if m else "").strip()
    return {"texto": q[:200], "todo": bool(re.search(r"\b(todo|toda la memoria|todos)\b", norm(text)))}


def _olvidar(db: Session, user: User, a: dict) -> Result:
    from app.models.agent_memory import AgentMemory
    stmt = select(AgentMemory).where(AgentMemory.user_id == user.id)
    if not a.get("todo"):
        q = (a.get("texto") or "").strip()
        if not q:
            return Result("Dígame qué debo olvidar (por ejemplo «olvida lo de la quebrada») o «olvida todo».")
        stmt = stmt.where(AgentMemory.text.ilike(f"%{q}%"))
    rows = db.scalars(stmt).all()
    for r in rows:
        db.delete(r)
    db.commit()
    return Result(f"Olvidé {len(rows)} nota(s) de la memoria." if rows else "No encontré nada que coincida.")


TOOLS.update({t.key: t for t in [
    Tool("recordar", "Guardar un dato en la memoria de proyecto", [
        "recuerda que la zona de estudio es huaraz", "memoriza que uso la division espacial", "ten en cuenta que el dem es glo30",
        "recuerda que prefiero informes cortos", "no olvides que el modelo base es random forest", "recuerda esto",
        "recuerda que trabajo en la cuenca del rio", "recuerda que la clave del proyecto es esta", "acuerdate que el area es ancash",
        "guarda en tu memoria que el equipo principal tiene 32 gb", "recuerda que mi zona es la quebrada",
        "recuerda que el inventario es de ingemmet", "recuerda que el usuario prefiere voz"],
        run=_recordar, args=_recordar_args),
    Tool("consultar_memoria", "Qué recuerda el agente", [
        "que recuerdas", "que tienes en memoria", "que sabes de mi proyecto", "muestrame la memoria", "lo que te pedi recordar"],
        run=_memoria),
    Tool("olvidar", "Borrar datos de la memoria de proyecto", [
        "olvida lo de huaraz", "borra la memoria", "olvida todo", "elimina el recuerdo del dem", "olvida eso"],
        confirm=True, run=_olvidar, args=_olvidar_args),
]})


# ───────────── NEUROVISION ─────────────
def _vision_estado(db: Session, user: User, a: dict) -> Result:
    from app.modules.neurovision.consolidation import detector_engines
    n = db.scalar(select(func.count()).select_from(DataRecord).where(DataRecord.data_type == "imagen_procesada")) or 0
    eng = detector_engines()["motores"]
    ops = ", ".join(f"{e['nombre']} ({'operativo' if e['operativo'] else 'instalado, sin modelo' if e['instalado'] else 'no instalado'})" for e in eng)
    return Result(f"NEUROVISION tiene {n} resultados de análisis. Motores: {ops}. La detección con clases requiere un "
                  "modelo entrenado con imágenes anotadas; hoy el análisis es determinista (OpenCV).",
                  action={"tipo": "navegar", "ruta": "/modulo/neurovision"})


def _vision_exportar(db: Session, user: User, a: dict) -> Result:
    from app.core.audit import audit
    from app.modules.neurovision import consolidation as cons
    from app.neurodata.service import UploadRejected
    try:
        rec = cons.export_features(db, user)
    except cons.ExportError as exc:
        return Result(str(exc))
    except UploadRejected as exc:
        db.rollback()
        return Result(f"La validación rechazó la exportación: {'; '.join(exc.messages)[:200]}")
    audit(db, "vision_exportar_atributos", user_id=user.id, target_type="data_record", target_id=rec.id, commit=False)
    db.commit()
    return Result(f"Exporté los atributos de visión a NEURODATA: «{rec.title}». Añada la columna objetivo antes de entrenar.",
                  action={"tipo": "navegar", "ruta": "/lab/datasets"}, data={"id": rec.id})


TOOLS.update({t.key: t for t in [
    Tool("vision_estado", "Estado de NEUROVISION y sus motores", [
        "como esta neurovision", "que puede detectar la vision", "hay detector de objetos", "estado del analisis de imagenes",
        "que motores de vision hay", "puedes detectar grietas en fotos"], run=_vision_estado),
    Tool("vision_exportar", "Exportar atributos de imágenes a NEURODATA", [
        "exporta los atributos de vision", "pasa los resultados de imagenes a un dataset", "exporta las caracteristicas de las fotos",
        "crea un dataset con los analisis de imagen", "exporta neurovision para entrenar"],
        min_role="analista", confirm=True, run=_vision_exportar),
]})


# Herramientas territoriales (NEUROSIM): se registran al final para que existan todas las demás.
from app.modules.neurovoice import territorial_tools  # noqa: E402,F401
from app.modules.neurovoice import knowledge_tools  # noqa: E402,F401
from app.modules.neurovoice import geo_tools  # noqa: E402,F401
from app.modules.neurovoice import report_tools  # noqa: E402,F401
