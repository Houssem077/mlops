from datetime import datetime
from typing import Any, Dict

from pydantic import BaseModel, Field


class EnrichmentRequest(BaseModel):
    event: Dict[str, Any] = Field(default_factory=dict)


class EnrichmentResponse(BaseModel):
    status: str
    enriched: bool
    message: str
    event: Dict[str, Any] = Field(default_factory=dict)
    details: Dict[str, Any] = Field(default_factory=dict)
    enriched_at: datetime