"""Voice Notes: notas de investigación propias, asociables a registros, eventos, ejecuciones y escenarios."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.security import ROLE_LEVELS, get_current_user
from app.database.session import get_db
from app.models import User
from app.models.voice import LINK_TYPES, VoiceNote

router = APIRouter(prefix="/api/voice-notes", tags=["Voice Notes"])


class NoteIn(BaseModel):
    title: str = Field(default="", max_length=160)
    body: str = Field(default="", max_length=20000)
    language: str = Field(default="es", pattern=r"^[a-z]{2,3}$")
    transcript: str | None = Field(default=None, max_length=50000)
    transcript_consent: bool = False
    linked_type: str | None = None
    linked_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def _rules(self):
        if not (self.title.strip() or self.body.strip() or self.transcript):
            raise ValueError("La nota está vacía.")
        if self.transcript and not self.transcript_consent:
            raise ValueError("Para guardar la transcripción se necesita el consentimiento explícito.")
        if (self.linked_type is None) != (self.linked_id is None):
            raise ValueError("linked_type y linked_id van juntos.")
        if self.linked_type and self.linked_type not in LINK_TYPES:
            raise ValueError(f"linked_type debe ser uno de: {', '.join(LINK_TYPES)}.")
        return self


def _out(n: VoiceNote) -> dict:
    return {"id": n.id, "created_at": n.created_at, "user_id": n.user_id, "title": n.title, "body": n.body,
            "language": n.language, "transcript": n.transcript, "transcript_consent": n.transcript_consent,
            "linked_type": n.linked_type, "linked_id": n.linked_id,
            "audio": bool(n.audio_path), "audio_sha256": n.audio_sha256, "audio_bytes": n.audio_bytes}


@router.post("", status_code=201)
def create(body: NoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    note = VoiceNote(user_id=user.id, **body.model_dump())
    db.add(note)
    db.flush()
    audit(db, "voice_note_crear", user_id=user.id, target_type="voice_note", target_id=note.id,
          details={"transcripcion": bool(note.transcript), "vinculo": note.linked_type}, commit=False)
    db.commit()
    return _out(note)


@router.get("")
def list_notes(linked_type: str | None = None, linked_id: str | None = None, limit: int = 100,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    """Cada usuario ve sus notas; el administrador ve todas."""
    stmt = select(VoiceNote).order_by(VoiceNote.created_at.desc()).limit(max(1, min(limit, 500)))
    if ROLE_LEVELS.get(user.role_key, 0) < ROLE_LEVELS["admin"]:
        stmt = stmt.where(VoiceNote.user_id == user.id)
    if linked_type:
        stmt = stmt.where(VoiceNote.linked_type == linked_type)
    if linked_id:
        stmt = stmt.where(VoiceNote.linked_id == linked_id)
    return [_out(n) for n in db.scalars(stmt)]


@router.get("/{note_id}")
def get_note(note_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    n = db.get(VoiceNote, note_id)
    if n is None or (n.user_id != user.id and user.role_key != "admin"):
        raise HTTPException(404, "Nota no encontrada.")
    return _out(n)


AUDIO_MAX_BYTES = 5 * 1024 * 1024
AUDIO_TYPES = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3", "audio/wav": ".wav"}


@router.post("/{note_id}/audio")
async def upload_audio(note_id: str, file: UploadFile = File(...), consent: bool = Form(...),
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Adjunta la grabación a una nota PROPIA. Exige consentimiento explícito; queda solo en este equipo."""
    import hashlib

    from app.core.config import settings

    n = db.get(VoiceNote, note_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Nota no encontrada.")
    if not consent:
        raise HTTPException(422, "Para guardar la grabación se necesita el consentimiento explícito.")
    ctype = (file.content_type or "").split(";")[0].strip()
    if ctype not in AUDIO_TYPES:
        raise HTTPException(415, "Formato de audio no admitido (webm, ogg, m4a, mp3 o wav).")
    data = await file.read(AUDIO_MAX_BYTES + 1)
    if len(data) > AUDIO_MAX_BYTES:
        raise HTTPException(413, "La grabación supera 5 MB.")
    if not data:
        raise HTTPException(422, "La grabación está vacía.")
    folder = settings.uploads_dir / "voice"
    folder.mkdir(parents=True, exist_ok=True)
    rel = f"voice/{n.id}{AUDIO_TYPES[ctype]}"
    (settings.uploads_dir / rel).write_bytes(data)
    n.audio_path, n.audio_sha256, n.audio_bytes = rel, hashlib.sha256(data).hexdigest(), len(data)
    audit(db, "voice_note_audio", user_id=user.id, target_type="voice_note", target_id=n.id, commit=False,
          details={"bytes": len(data), "sha256": n.audio_sha256})
    db.commit()
    return _out(n)


@router.get("/{note_id}/audio")
def get_audio(note_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse

    from app.core.config import settings

    n = db.get(VoiceNote, note_id)
    if n is None or (n.user_id != user.id and user.role_key != "admin") or not n.audio_path:
        raise HTTPException(404, "Grabación no encontrada.")
    path = (settings.uploads_dir / n.audio_path).resolve()
    if settings.uploads_dir.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Grabación no encontrada.")
    return FileResponse(path, headers={"Cache-Control": "no-store"})
