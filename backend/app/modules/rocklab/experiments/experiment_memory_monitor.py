"""Monitor de memoria para el equipo de 4 GB.

No mata el proceso: si la RAM libre no alcanza, la campaña se pausa y queda
reanudable. La estimación es deliberadamente conservadora y se contrasta con el
consumo real del piloto.
"""
from __future__ import annotations

from app.core import hardware

from ..paths import rocklab_dir

# Memoria ADICIONAL estimada por experimento (medida en el piloto de humo:
# un Random Forest de 100 árboles sobre 724 filas añadió ~5 MB y el proceso
# completo quedó en ~162 MB). Se deja un margen amplio para no confundir el
# consumo total del proceso con el incremento de cada experimento.
ESTIMATE_MB = {
    "dummy_majority": 10,
    "dummy_stratified": 10,
    "logistic": 25,
    "decision_tree": 15,
    "random_forest": 90,
    "extra_trees": 90,
    "hist_gradient_boosting": 70,
    "gradient_boosting": 90,
    "mlp": 70,
}


def available_mb() -> float | None:
    _, avail = hardware.memory_bytes()
    return round(avail / 2**20, 1) if avail else None


def estimate_mb(algorithm: str, n_rows: int = 800) -> float:
    base = ESTIMATE_MB.get(algorithm, 250)
    # 724 filas es el caso real; se escala suavemente por si el dataset crece.
    return round(base * max(1.0, n_rows / 800.0), 1)


def check(algorithm: str, n_rows: int, min_free_mb: float = 150.0) -> tuple[bool, dict]:
    need = estimate_mb(algorithm, n_rows)
    avail = available_mb()
    detail = {"necesita_mb": need, "disponible_mb": avail, "margen_mb": min_free_mb,
              "perfil": hardware.detect_profile().name}
    if avail is None:
        detail["motivo"] = "No se pudo leer la memoria disponible; se continúa con cautela."
        return True, detail
    ok = avail >= need + min_free_mb
    if not ok:
        detail["motivo"] = (f"RAM libre {avail:.0f} MB < {need:.0f} MB + {min_free_mb:.0f} MB de margen. "
                            "Campaña pausada; se puede reanudar al liberar memoria.")
    return ok, detail


def snapshot() -> dict:
    return hardware.snapshot() | {"rocklab_dir": str(rocklab_dir())}
