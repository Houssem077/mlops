import logging
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException

try:
    from dotenv import load_dotenv

    load_dotenv(encoding="utf-8")
except ImportError:
    pass

from app.deployment_client import trigger_deployment
from app.artifact_manager import ArtifactManager
from app.config import AgentConfig
from app.database import ModelRegistryRepository
from app.promotion_policy import PromotionPolicy
from app.schemas import (
    ModelRegistryRecord,
    PromotionActionResponse,
    PromotionEvaluation,
    PromotionEvaluationRequest,
    PromotionRequest,
    RejectionRequest,
)


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

config = AgentConfig.from_env()

repository = ModelRegistryRepository(config)
artifact_manager = ArtifactManager(config)
promotion_policy = PromotionPolicy(config)

app = FastAPI(
    title="Model Promotion Agent",
    description="Agent responsible for approving, rejecting, and activating retrained candidate models.",
    version="1.0.0",
)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "agent": "model-promotion-agent",
        "model_registry_table": {
            "schema": config.model_registry_schema,
            "table": config.model_registry_table,
        },
        "deployment_manifest_path": config.deployment_manifest_path,
        "promotion_policy": {
            "min_acceptable_accuracy": config.min_acceptable_accuracy,
            "min_acceptable_macro_f1": config.min_acceptable_macro_f1,
            "max_allowed_macro_f1_drop": config.max_allowed_macro_f1_drop,
            "max_allowed_weighted_f1_drop": config.max_allowed_weighted_f1_drop,
        },
    }


@app.get("/promotion/candidates", response_model=List[ModelRegistryRecord])
def get_candidate_models() -> List[ModelRegistryRecord]:
    rows = repository.fetch_candidates(limit=config.candidates_limit)

    return [
        ModelRegistryRecord(**row)
        for row in rows
    ]


@app.get("/promotion/active", response_model=Optional[ModelRegistryRecord])
def get_active_model() -> Optional[ModelRegistryRecord]:
    active_model = repository.fetch_active_model()

    if active_model is None:
        return None

    return ModelRegistryRecord(**active_model)


@app.post("/promotion/evaluate", response_model=PromotionEvaluation)
def evaluate_candidate(
    request: PromotionEvaluationRequest,
) -> PromotionEvaluation:
    try:
        candidate = repository.fetch_model_by_version(request.model_version)

        if candidate is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model version {request.model_version} was not found.",
            )

        baseline = _resolve_baseline_model(request.baseline_model_version)

        artifact_validation = artifact_manager.validate_artifacts(candidate)

        return promotion_policy.evaluate(
            candidate=candidate,
            baseline=baseline,
            artifact_validation=artifact_validation,
            force=request.force,
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Model evaluation failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc


@app.post("/promotion/promote", response_model=PromotionActionResponse)
def promote_candidate(
    request: PromotionRequest,
) -> PromotionActionResponse:
    try:
        candidate = repository.fetch_model_by_version(request.model_version)

        if candidate is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model version {request.model_version} was not found.",
            )

        baseline = _resolve_baseline_model(request.baseline_model_version)

        artifact_validation = artifact_manager.validate_artifacts(candidate)

        evaluation = promotion_policy.evaluate(
            candidate=candidate,
            baseline=baseline,
            artifact_validation=artifact_validation,
            force=request.force,
        )

        if not evaluation.approved:
            return PromotionActionResponse(
                status="REJECTED_BY_POLICY",
                message="Candidate model was not promoted because it does not satisfy the promotion policy.",
                evaluation=evaluation,
                registry_update={},
                deployment_manifest={},
            )

        manifest = artifact_manager.build_deployment_manifest(
            model_record=candidate,
            artifact_validation=artifact_validation,
        )

        manifest_result = {}

        if request.activate:
            manifest_result = artifact_manager.write_deployment_manifest(manifest)

        registry_update = repository.promote_model(
            registry_id=candidate["id"],
            activate=request.activate,
            approved_by=request.approved_by,
            notes=request.notes,
            deployment_manifest=manifest,
        )
        deployment_trigger_result = None

        if request.activate and registry_update.get("updated") is True:
            deployment_trigger_result = trigger_deployment(
                model_version=request.model_version,
                deployed_by=request.approved_by or "model-promotion-agent",
                notes="Automatic deployment after successful model promotion.",
                force=False,
                verify_after_reload=True,
            )

        return PromotionActionResponse(
            status="SUCCESS",
            message=(
                "Candidate model has been activated successfully."
                if request.activate
                else "Candidate model has been approved successfully."
            ),
            evaluation=evaluation,
            registry_update=registry_update,
            deployment_manifest=manifest_result or manifest,
            deployment_trigger_result=deployment_trigger_result,
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Model promotion failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc


@app.post("/promotion/reject", response_model=PromotionActionResponse)
def reject_candidate(
    request: RejectionRequest,
) -> PromotionActionResponse:
    try:
        candidate = repository.fetch_model_by_version(request.model_version)

        if candidate is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model version {request.model_version} was not found.",
            )

        registry_update = repository.reject_model(
            registry_id=candidate["id"],
            rejected_by=request.rejected_by,
            reason=request.reason,
        )

        return PromotionActionResponse(
            status="SUCCESS",
            message="Candidate model has been rejected successfully.",
            evaluation=None,
            registry_update=registry_update,
            deployment_manifest={},
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Model rejection failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc


def _resolve_baseline_model(
    baseline_model_version: Optional[str],
) -> Optional[Dict[str, Any]]:
    if baseline_model_version:
        return repository.fetch_model_by_version(baseline_model_version)

    return repository.fetch_active_model()