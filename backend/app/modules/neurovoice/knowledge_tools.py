"""NEURO AGENT CORE · explicaciones de la plataforma y de sus módulos (explain_platform, explain_module).

Las respuestas salen del CÓDIGO y la DOCUMENTACIÓN reales: el registro de NEUROCORE (descriptores: descripción, entradas,
salidas, capacidades implementadas, dependencias, limitaciones; el estado se DERIVA de las capacidades) y AGENTS.md /
docs/. Si algo no está documentado, se dice; nunca se inventa una funcionalidad. Siempre se citan las fuentes.
"""
from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT
from app.models import User
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice.agent import Result, Tool, norm

FICHAS = "docs/FICHAS_TECNICAS_MODULOS.md"


def _plain(text: str) -> str:
    """Sin marcas de Markdown (**, `): el asistente lee sus respuestas en voz alta y no debe decir «asterisco»."""
    return re.sub(r"\s+", " ", re.sub(r"[*`]", "", text)).strip()


def _cut(text: str, n: int) -> str:
    text = _plain(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _section(md: Path, title: str) -> list[str]:
    """Líneas de la sección «## title» de un Markdown (vacío si el archivo o la sección no existen)."""
    try:
        lines = md.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out, on = [], False
    for ln in lines:
        if ln.startswith("## "):
            if on:
                break
            on = ln[3:].strip().lower().startswith(title.lower())
            continue
        if on:
            out.append(ln)
    return out


def _registry():
    from app.neurocore.registry import registry
    return registry


def find_module(text: str):
    """Módulo mencionado en el texto: por nombre, nombre en clave, clave o palabras clave (el mejor; None si ninguno)."""
    t = f" {norm(text)} "
    best, best_score = None, 0
    for d in _registry().all():
        score = 0
        for name in (d.name, d.codename or "", d.key):
            n = norm(name)
            if n and f" {n} " in t:
                score = max(score, 10 + len(n))
        score += sum(2 for k in d.keywords if k and f" {norm(k)} " in t)
        if score > best_score:
            best, best_score = d, score
    return best


def _platform(db: Session, user: User, a: dict) -> Result:
    reg = _registry().all()
    by = {"operativo": 0, "parcial": 0, "en_desarrollo": 0}
    for d in reg:
        by[d.status.value] += 1
    agents = PROJECT_ROOT / "AGENTS.md"
    what = " ".join(ln.strip() for ln in _section(agents, "Qué es") if ln.strip())
    tech = []
    for ln in _section(agents, "Arquitectura"):
        cells = [c.strip().strip("`") for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] in ("Interfaz", "API", "Datos", "Cálculo"):
            tech.append(f"{cells[0].lower()}: {cells[1]}")
    from app.modules.neurotraining import trainer
    algos = sorted({a for t in trainer.ALGORITHMS.values() for a in t})
    sources = ["registro de NEUROCORE"] + (["AGENTS.md"] if what else [])
    if not what:
        what = "Sistema de inteligencia territorial (la descripción de AGENTS.md no está disponible en este equipo)."
    reply = (
        f"{_cut(what, 420)} Está organizada en {len(reg)} módulos registrados en NEUROCORE: {by['operativo']} operativos, "
        f"{by['parcial']} parciales y {by['en_desarrollo']} en desarrollo. "
        + (f"Tecnologías: {'; '.join(tech)}. " if tech else "")
        + f"IA: modelos entrenables con validación espacial ({', '.join(algos)}; las redes neuronales son perceptrones multicapa"
        + (" y una red profunda opcional con PyTorch" if "red_profunda" in algos else "")
        + "), y el propio asistente usa una red neuronal local para interpretar su intención. Las métricas son experimentales: no "
        "son alertas oficiales ni sustituyen a INDECI/COEN, y ningún modelo está validado para decidir sobre un lugar. "
        f"Fuentes: {', '.join(sources)}. Pregúnteme por un módulo concreto («explícame NEURODISASTER») para ver sus entradas, "
        "salidas y limitaciones.")
    return Result(_plain(reply), data={"fuentes": sources})


def _module(db: Session, user: User, a: dict) -> Result:
    d = find_module(a.get("texto", ""))
    if d is None:
        names = ", ".join(x.codename or x.name for x in _registry().all()[:10])
        return Result(f"¿De qué módulo quiere que le hable? Por ejemplo: {names}… Diga su nombre y le explico qué hace, "
                      "con qué datos trabaja, qué produce y qué le falta.")
    done = [c.description for c in d.capabilities if c.implemented]
    todo = [c.description for c in d.capabilities if not c.implemented]
    deps = []
    for k in d.dependencies:
        dep = _registry().get(k)
        deps.append(dep.codename or dep.name if dep else k)
    parts = [f"{d.codename or d.name} ({d.name}): {_cut(d.description, 260)}",
             f"Estado: {d.status.value}, {len(done)} de {len(d.capabilities)} capacidades implementadas."]
    if d.inputs:
        parts.append("Entradas: " + _cut("; ".join(d.inputs), 220) + ".")
    if done:
        parts.append("Procesos que ya hace: " + _cut("; ".join(done[:3]), 380) + ("…" if len(done) > 3 else "") + ".")
    if d.outputs:
        parts.append("Salidas: " + _cut("; ".join(d.outputs), 220) + ".")
    if deps:
        parts.append("Se apoya en: " + ", ".join(deps) + ".")
    if todo:
        parts.append(f"Pendiente: {_cut('; '.join(todo[:3]), 300)}" + ("…" if len(todo) > 3 else "") + ".")
    if d.limitations:
        parts.append("Limitación principal: " + _cut(d.limitations[0], 300))
    parts.append(f"Fuentes: descriptor del módulo en NEUROCORE (código) y {FICHAS}.")
    return Result(_plain(" ".join(parts)), data={"modulo": d.key, "fuentes": ["descriptor NEUROCORE", FICHAS]})


TOOLS_NEW = [
    Tool("explain_platform", "Explicar qué es la plataforma, cómo está organizada y qué le falta", [
        "explicame que es esta plataforma", "explicame el proyecto", "que es neuroambiental ia", "para que sirve este sistema",
        "de que trata el proyecto", "cuentame sobre la plataforma", "que problema resuelve neuroambiental",
        "como esta organizada la plataforma", "que tecnologias usa el proyecto", "como funcionan las redes neuronales en el proyecto",
        "que modulos estan terminados y cuales en desarrollo", "dame un resumen tecnico del sistema"],
        run=_platform, args=lambda text: {"texto": text}),
    Tool("explain_module", "Explicar un módulo: qué hace, entradas, salidas, límites y relaciones", [
        "como funciona el modulo de prediccion ambiental", "explicame el modulo neurodisaster", "que hace neurodata",
        "como funciona neurovision", "explicame neuro training", "que entradas y salidas tiene el modulo de alertas",
        "para que sirve el simulador de caida de rocas", "explicame el modulo neuro 3d", "como funciona el motor de validacion",
        "que hace el modulo de terreno"],
        run=_module, args=lambda text: {"texto": text}),
]
ag.TOOLS.update({t.key: t for t in TOOLS_NEW})
