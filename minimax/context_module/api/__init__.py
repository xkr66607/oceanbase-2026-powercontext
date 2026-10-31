"""HTTP API contract definitions (transport implementation is M2)."""

from .contract import CONTEXT_CONTRACT_VERSION, ContextRequest, ContextResponse
from .endpoints import (
    API_PREFIX,
    ENDPOINTS,
    ErrorResponse,
    HealthResponse,
    IngestRequest,
    IngestResponse,
    TaskResponse,
    TaskSaveRequest,
)

__all__ = [
    "API_PREFIX",
    "CONTEXT_CONTRACT_VERSION",
    "ContextRequest",
    "ContextResponse",
    "ENDPOINTS",
    "ErrorResponse",
    "HealthResponse",
    "IngestRequest",
    "IngestResponse",
    "TaskResponse",
    "TaskSaveRequest",
]