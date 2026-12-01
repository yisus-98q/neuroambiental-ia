"""AI PROVIDER ADAPTER de NEURO AGENT CORE.

El «cerebro» que interpreta las órdenes es intercambiable:
- `local` (predeterminado): red neuronal propia (MLP sobre n-gramas), sin internet ni costo.
- Proveedores LLM externos (Anthropic, Gemini, OpenAI): se declaran pero NO se usan hasta que el usuario configure
  la clave en el .env del backend y active el proveedor (NEURO_AGENT_PROVIDER). Nunca se llaman en las pruebas
  ni se activan solos; la clave no sale del backend.
Las herramientas y los permisos son los mismos con cualquier proveedor: el modelo solo puede ELEGIR herramientas
registradas; no ejecuta código ni accede a archivos o a la base de datos directamente.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str
    kind: str              # local, externo
    configured: bool
    active: bool
    cost: str
    note: str


class LocalProvider:
    key = "local"
    method = "red_neuronal_local_mlp"

    def interpret(self, text: str) -> tuple[str, float, list]:
        from app.modules.neurovoice import agent as ag
        return ag.NET.predict(text)


_EXTERNAL = {
    "anthropic": ("Anthropic Claude", "ANTHROPIC_API_KEY"),
    "gemini": ("Google Gemini", "GEMINI_API_KEY"),
    "openai": ("OpenAI", "OPENAI_API_KEY"),
}


def requested() -> str:
    return os.environ.get("NEURO_AGENT_PROVIDER", "local").strip().lower() or "local"


def active_provider() -> LocalProvider:
    """Hoy solo el proveedor local está implementado y probado. Si se pide uno externo, se informa en /provider y
    se sigue usando el local (nunca se hacen llamadas de pago no implementadas ni no autorizadas)."""
    return LocalProvider()


def status() -> list[ProviderInfo]:
    req = requested()
    out = [ProviderInfo("local", "Red neuronal local NEUROAMBIENTAL", "local", True, True, "0 USD",
                        "Clasificador de intenciones entrenado con frases en español; funciona sin internet.")]
    for key, (name, env) in _EXTERNAL.items():
        has_key = bool(os.environ.get(env, "").strip())
        out.append(ProviderInfo(key, name, "externo", has_key, False, "de pago según uso",
                                ("Clave detectada. " if has_key else f"Sin clave ({env} en el .env del backend). ")
                                + ("Solicitado en NEURO_AGENT_PROVIDER, pero " if req == key else "")
                                + "la conexión con tool calling está pendiente de implementar y autorizar."))
    return out
