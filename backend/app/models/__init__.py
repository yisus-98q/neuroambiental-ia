"""Importa todos los modelos para que Alembic y SQLAlchemy los registren."""
from app.models.biodiversity import Observation, Species  # noqa: F401
from app.models.data import DataRecord, Document, Measurement, Sensor
from app.models.identity import AuditLog, Role, User, UserSession
from app.models.operations import (
    AIModel,
    Alert,
    AlertFollowup,
    Conversation,
    ConversationMessage,
    Event,
    Prediction,
    Report,
    Run,
)
from app.models.territory import Coordinate, Source, Territory
from app.models.validation import Approval, Evaluation, Experiment  # noqa: F401
from app.models.simulator import SimScenario  # noqa: F401
from app.models.voice import VoiceNote  # noqa: F401
from app.models.settings import UserSetting  # noqa: F401
from app.models.agent import AgentExecution  # noqa: F401
from app.models.automation import AutomationEvent  # noqa: F401
from app.models.campaign import ExperimentCampaign  # noqa: F401
from app.models.agent_memory import AgentMemory  # noqa: F401
from app.models.job import Job  # noqa: F401

__all__ = [
    "AIModel", "Alert", "AlertFollowup", "AuditLog", "Conversation", "ConversationMessage",
    "Coordinate", "DataRecord", "Document", "Event", "Measurement", "Prediction", "Report",
    "Role", "Run", "Sensor", "Source", "Territory", "User", "UserSession",
]
