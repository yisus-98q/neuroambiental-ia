"""NEUROVOICE · síntesis local con Piper (MIT) y la voz es_MX «claude» (Apache 2.0, femenina por su tono medido).

Todo ocurre en este equipo: el texto no sale a internet. Rutas por variables de entorno (en el .env local):
  NEURO_PIPER_EXE    ruta a piper.exe
  NEURO_PIPER_VOICE  ruta al modelo .onnx (con su .onnx.json al lado)
Si faltan o fallan, status() lo dice y el navegador usa su propia voz (fallback).
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from pathlib import Path

MAX_CHARS = 1500
TIMEOUT_S = 90
_LOCK = threading.Lock()            # una síntesis a la vez: protege la memoria del equipo de 4 GB

VOICES = {   # solo las voces instaladas y comprobadas; otras lenguas quedan declaradas como pendientes
    "es_MX-claude-high": {"idioma": "es-MX", "genero": "femenina (F0 mediano medido ≈175 Hz)", "licencia": "Apache-2.0",
                          "calidad": "high", "estado": "instalada y probada"},
}
PENDING_LANGUAGES = {"en": "pendiente", "pt": "pendiente",
                     "qu": "pendiente: no hay voz Piper de quechua comprobada",
                     "ay": "pendiente: no hay voz Piper de aimara comprobada"}


def _paths() -> tuple[Path | None, Path | None]:
    exe, voice = os.environ.get("NEURO_PIPER_EXE", "").strip(), os.environ.get("NEURO_PIPER_VOICE", "").strip()
    return (Path(exe) if exe else None), (Path(voice) if voice else None)


def status() -> dict:
    exe, voice = _paths()
    problems = []
    if not exe or not exe.is_file():
        problems.append("NEURO_PIPER_EXE no configurado o no existe")
    if not voice or not voice.is_file() or not Path(str(voice) + ".json").is_file():
        problems.append("NEURO_PIPER_VOICE no configurado o falta el .onnx/.onnx.json")
    name = voice.stem if voice else None
    return {"motor": "Piper (local)", "disponible": not problems, "problemas": problems, "voz": name,
            "detalle_voz": VOICES.get(name or ""), "otras_lenguas": PENDING_LANGUAGES,
            "privacidad": "La síntesis ocurre en este equipo; el texto no sale a internet."}


def clean_rate(rate: float) -> float:
    """Velocidad 0,5–1,5 (1 = normal). Piper usa length_scale = 1/velocidad; 0,9 da el ritmo moderado pedido."""
    return min(max(float(rate), 0.5), 1.5)


def synthesize(text: str, rate: float = 0.9) -> bytes:
    st = status()
    if not st["disponible"]:
        raise RuntimeError("Piper no está disponible: " + "; ".join(st["problemas"]))
    text = " ".join(text.split())[:MAX_CHARS]
    if not text:
        raise ValueError("No hay texto para sintetizar.")
    exe, voice = _paths()
    with _LOCK, tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "voz.wav"
        r = subprocess.run([str(exe), "-m", str(voice), "--length_scale", f"{1 / clean_rate(rate):.3f}",
                            "-f", str(out)], input=text.encode("utf-8"), capture_output=True, timeout=TIMEOUT_S,
                           cwd=str(exe.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not out.is_file() or out.stat().st_size < 1000:
            raise RuntimeError(f"Piper falló (código {r.returncode}): {r.stderr.decode('utf-8', 'replace')[-300:]}")
        return out.read_bytes()
