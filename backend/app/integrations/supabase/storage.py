"""Subida controlada de archivos de NEURODATA a Supabase Storage (buckets privados).

Reglas:
- Solo a petición explícita de un analista o administrador; nunca automáticamente.
- No se sube nada cuya licencia no esté revisada o sea restringida (p. ej. INGEMMET «uso interno»).
- Se verifica el SHA-256 del archivo local contra el registrado antes de subir.
- Descarga solo mediante URL firmada de corta duración, generada por el backend tras comprobar permisos.
"""
from __future__ import annotations

import hashlib
import mimetypes
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import settings
from app.integrations.supabase.client import SupabaseClient
from app.integrations.supabase.sync import push_profile, row_of
from app.models import DataRecord, User

BUCKETS = ("datasets", "imagenes", "documentos", "informes", "evidencias", "geoespacial", "simulaciones", "voz")
_BY_TYPE = {"imagen": "imagenes", "documento": "documentos", "geojson": "geoespacial", "raster_dem": "geoespacial",
            "raster": "geoespacial", "csv": "datasets"}
_RESTRICTED_WORDS = ("uso interno", "restring", "no redistribu", "propietari", "privad", "desconocida")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class StorageRefused(Exception):
    """Subida rechazada por una regla de protección de datos (no es un error de conexión)."""


def bucket_for(record: DataRecord) -> str:
    dt = (record.data_type or "").lower()
    if dt in _BY_TYPE:
        return _BY_TYPE[dt]
    if dt.startswith("raster") or dt.startswith("geo"):
        return "geoespacial"
    return "datasets"


def restriction_reason(record: DataRecord) -> str | None:
    src = record.source
    if src is None:
        return "El registro no tiene fuente."
    if not src.terms_reviewed:
        return f"La licencia de la fuente «{src.name}» no está revisada."
    lic = (src.license or "").lower()
    if any(w in lic for w in _RESTRICTED_WORDS):
        return f"La licencia «{src.license}» de «{src.name}» no permite subir el archivo."
    return None


def _local_file(record: DataRecord) -> Path:
    if not record.file_path:
        raise StorageRefused("El registro no tiene archivo asociado.")
    base = settings.uploads_dir.resolve()
    path = (base / record.file_path).resolve()
    if base not in path.parents or not path.is_file():
        raise StorageRefused("El archivo local no existe o está fuera de la carpeta de cargas.")
    return path


def upload_record(client: SupabaseClient, record: DataRecord, user: User) -> dict:
    reason = restriction_reason(record)
    if reason:
        raise StorageRefused(reason)
    path = _local_file(record)
    size = path.stat().st_size
    if size > MAX_UPLOAD_BYTES:
        raise StorageRefused(f"El archivo ocupa {size / 2**20:.1f} MB; el máximo para subir es 50 MB.")
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if record.sha256 and record.sha256 != sha:
        raise StorageRefused("El SHA-256 del archivo local no coincide con el registrado: no se sube.")
    bucket = bucket_for(record)
    remote_path = f"{record.data_type}/{record.id}/{sha}{path.suffix.lower()}"
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"

    # Dependencias del registro de artefacto: perfil, fuente y el propio registro.
    push_profile(client, user)
    client.upsert("sources", [row_of(record.source)])
    client.upsert("data_records", [row_of(record)])
    client.storage_upload(bucket, remote_path, data, ctype)
    artifact = {"id": hashlib.sha256(f"{bucket}/{remote_path}".encode()).hexdigest()[:32], "bucket": bucket,
                "path": remote_path, "owner_type": "data_record", "owner_id": record.id, "sha256": sha,
                "size_bytes": size, "content_type": ctype, "uploaded_by": user.id,
                "created_at": datetime.now(UTC).isoformat()}
    client.upsert("artifacts", [artifact], on_conflict="bucket,path")
    return artifact


def signed_url(client: SupabaseClient, bucket: str, path: str, expires_in: int = 600) -> str:
    if bucket not in BUCKETS:
        raise StorageRefused("Bucket desconocido.")
    found = client.select("artifacts", {"select": "id", "bucket": f"eq.{bucket}", "path": f"eq.{path}", "limit": "1"})
    if not found:
        raise StorageRefused("Ese archivo no está registrado en Supabase.")
    return client.storage_signed_url(bucket, path, expires_in)
