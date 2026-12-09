from typing import Any, Dict

from fastapi import FastAPI

from app.config import settings
from app.enrichment_service import WorkerEnrichmentService
from app.schemas import EnrichmentRequest, EnrichmentResponse


enrichment_service = WorkerEnrichmentService()

app = FastAPI(
    title=settings.app_name,
    description="Adds Docker runtime metrics to log events before sending them to Data Drift.",
    version="1.0.0",
)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "agent": settings.app_name,
        "worker_id": settings.worker_id,
        "worker_ip": settings.worker_ip,
        "host_storage_path": settings.host_storage_path,
        "service_name_override": settings.service_name_override,
        "service_name_mapping": settings.service_name_mapping,
    }


@app.post("/enrich", response_model=EnrichmentResponse)
def enrich(request: EnrichmentRequest) -> EnrichmentResponse:
    return enrichment_service.enrich(request.event)