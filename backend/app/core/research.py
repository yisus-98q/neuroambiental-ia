"""Modo Analítica e Investigación: activación por usuario y control de acceso a NEURO LAB.

- Activar el modo NO concede permisos: solo los roles de RESEARCH_ROLES pueden activarlo.
- Las rutas de NEURO LAB exigen rol autorizado Y el modo activo (verificado en el servidor).
- Desactivarlo no detiene trabajos en curso ni borra datos.
"""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.database.session import get_db
from app.models import User
from app.models.settings import UserSetting

RESEARCH_ROLES = ("analista", "admin")


def can_research(user: User) -> bool:
    return user.role_key in RESEARCH_ROLES and user.is_active


def is_enabled(db: Session, user: User) -> bool:
    s = db.get(UserSetting, user.id)
    return bool(s and s.research_mode and can_research(user))


def set_mode(db: Session, target: User, on: bool, *, by: User) -> UserSetting:
    if on and not can_research(target):
        raise PermissionError("El rol del usuario no permite el Modo Analítica e Investigación (requiere analista o administrador).")
    s = db.get(UserSetting, target.id) or UserSetting(user_id=target.id)
    s.research_mode = on
    s.updated_at = datetime.now(UTC)
    s.updated_by = by.id
    db.add(s)
    return s


def require_research(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    if not can_research(user):
        raise HTTPException(403, "NEURO LAB requiere el rol analista o administrador.")
    if not is_enabled(db, user):
        raise HTTPException(403, "Active el Modo Analítica e Investigación en Configuración para usar NEURO LAB.")
    return user
