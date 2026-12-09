import logging
from typing import Any, Dict

from fastapi import FastAPI, HTTPException

try:
    from dotenv import load_dotenv

    load_dotenv(encoding="utf-8")
except ImportError:
    pass

from app.config import AgentConfig
from app.database import DatabaseRepository
from app.dataset_builder import DatasetBuilder
from app.model_registry import ModelRegistry
from app.schemas import (
    DatasetSummary,
    RetrainRequest,
    RetrainResponse,
)
from app.train import RetrainingTrainer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

config = AgentConfig.from_env()

repository = DatabaseRepository(config)
trainer = RetrainingTrainer(config)
model_registry = ModelRegistry(config, repository)


app = FastAPI(
    title="Retrain Agent",
    description="Agent responsible for retraining the incident remediation ML model.",
    version="1.0.0",
)


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "agent": "retrain-agent",
        "current_model_version": config.current_model_version,
        "default_next_model_version": config.default_next_model_version,
        "prediction_history_table": {
            "schema": config.prediction_history_schema,
            "table": config.prediction_history_table,
        },
        "model_registry_table": {
            "schema": config.model_registry_schema,
            "table": config.model_registry_table,
        },
        "artifacts_dir": config.artifacts_dir,
    }


@app.post("/retrain/run", response_model=RetrainResponse)
def run_retraining(request: RetrainRequest) -> RetrainResponse:
    try:
        current_model_version = (
            request.current_model_version
            or config.current_model_version
        )

        candidate_model_version = (
            request.next_model_version
            or config.default_next_model_version
        )

        max_rows = request.max_rows or config.max_training_rows

        min_validated_samples = (
            request.min_validated_samples
            or config.min_validated_samples
        )

        test_size = request.test_size or config.test_size
        random_state = request.random_state or config.random_state

        enable_model_comparison = (
            request.enable_model_comparison
            if request.enable_model_comparison is not None
            else config.enable_model_comparison
        )

        history_dataframe = repository.fetch_validated_training_data(
            max_rows=max_rows,
        )

        dataset_builder = DatasetBuilder(
            min_validated_samples=min_validated_samples,
            min_samples_per_class=config.min_samples_per_class,
        )

        dataset = dataset_builder.build(history_dataframe)

        selected_candidate, candidate_results = trainer.train(
            dataset=dataset,
            test_size=test_size,
            random_state=random_state,
            enable_model_comparison=enable_model_comparison,
        )

        dataset_summary = DatasetSummary(
            total_rows_loaded=dataset.total_rows_loaded,
            total_rows_used=dataset.total_rows_used,
            class_distribution=dataset.class_distribution,
            feature_count=dataset.feature_count,
            classes=dataset.classes,
        )

        candidates_metadata = [
            candidate.model_dump()
            if hasattr(candidate, "model_dump")
            else candidate.dict()
            for candidate in candidate_results
        ]

        artifacts = {}
        registry_insert = {}
        promotion_trigger_result = {
            "triggered": False,
            "success": False,
            "reason": "Artifacts were not saved, so promotion was not triggered.",
        }
        if request.save_artifacts:
            registry_result = model_registry.save_candidate_model(
                model_version=candidate_model_version,
                strategy=request.strategy,
                selected_candidate=selected_candidate,
                dataset=dataset,
                candidates_metadata=candidates_metadata,
            )

            artifacts = registry_result["artifacts"]
            registry_insert = registry_result["registry_insert"]
            promotion_trigger_result = {
                "triggered": False,
                "success": False,
                "reason": (
                    "Candidate saved. Independent evaluation "
                    "and explicit approval are required."
                ),
            }

        return RetrainResponse(
            status="SUCCESS",
            message="Retraining completed successfully.",
            strategy=request.strategy,
            current_model_version=current_model_version,
            candidate_model_version=candidate_model_version,
            selected_model_name=selected_candidate["model_name"],
            dataset_summary=dataset_summary,
            candidates=candidate_results,
            selected_evaluation=selected_candidate["evaluation"],
            artifacts=artifacts,
            registry_insert=registry_insert,
            promotion_trigger_result=promotion_trigger_result,
        )

    except Exception as exc:
        logger.exception("Retraining failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc