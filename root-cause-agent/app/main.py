import logging
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI, HTTPException

try:
    from dotenv import load_dotenv

    load_dotenv(encoding="utf-8")
except ImportError:
    pass

from app.database import DatabaseManager
from app.learning_strategy_client import trigger_learning_strategy
from app.model_loader import (
    get_model_metadata,
    get_model_runtime_info,
    load_models,
    predict_action,
    reload_models,
)
from app.remediation_client import trigger_remediation
from app.persistence_gate import evaluate_persistence_gate
from app.schemas import IncidentInput, PredictionOutput


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

database_manager = DatabaseManager()


def _to_dict(model: IncidentInput) -> Dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump()

    return model.dict()


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_models()
    logger.info("Prediction model loaded successfully")
    yield


app = FastAPI(
    title="Incident Remediation Prediction API",
    description="FastAPI service for AIOps incident remediation prediction.",
    version="4.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> Dict[str, Any]:
    metadata = get_model_metadata()
    runtime_info = get_model_runtime_info()

    return {
        "status": "ok",
        "model_loaded": runtime_info.get("model_loaded", False),
        "model_version": metadata.get("model_version", "unknown"),
        "model_name": metadata.get("model_name", "unknown"),
        "model_source": runtime_info.get("model_source"),
        "deployment_manifest_loaded": runtime_info.get(
            "deployment_manifest_loaded",
            False,
        ),
        "model_paths": {
            "pipeline_path": runtime_info.get("pipeline_path"),
            "label_encoder_path": runtime_info.get("label_encoder_path"),
            "metadata_path": runtime_info.get("metadata_path"),
        },
        "database_enabled": database_manager.enabled,
        "incident_table": {
            "schema": database_manager.incident_schema,
            "table": database_manager.incident_table,
        },
        "prediction_history_table": {
            "schema": database_manager.history_schema,
            "table": database_manager.history_table,
        },
    }


@app.post("/model/reload")
def reload_active_model() -> Dict[str, Any]:
    try:
        return reload_models()

    except Exception as exc:
        logger.exception("Model reload failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc


@app.post("/predict", response_model=PredictionOutput)
def predict(incident: IncidentInput) -> Dict[str, Any]:
    try:
        incident_data = _to_dict(incident)

        prediction_result = predict_action(incident_data)

        database_update = database_manager.save_incident_observation(
            incident_data=incident_data,
            predicted_action=prediction_result["recommended_action"],
        )

        history_insert = database_manager.insert_prediction_history(
            incident_data=incident_data,
            prediction_result=prediction_result,
            validated_action=None,
        )

        persistence_ok, persistence_reason = evaluate_persistence_gate(
            incident_data=incident_data,
            database_update=database_update,
            history_insert=history_insert,
        )
        if persistence_ok:
            remediation_result = trigger_remediation(
                incident_data=incident_data,
                prediction_result=prediction_result,
            )
        else:
            remediation_result = {
                "triggered": False,
                "success": False,
                "reason": persistence_reason,
            }

        learning_strategy_result = {
            "triggered": False,
            "success": False,
            "reason": "Prediction history was not inserted",
        }

        if history_insert.get("inserted") is True:
            learning_strategy_result = trigger_learning_strategy()

        prediction_result["database_update"] = database_update
        prediction_result["history_insert"] = history_insert
        prediction_result["remediation_result"] = remediation_result
        prediction_result["learning_strategy_result"] = learning_strategy_result

        logger.info(
            "Prediction completed for incident_id=%s action=%s confidence=%s remediation_triggered=%s learning_strategy_triggered=%s",
            incident_data.get("id"),
            prediction_result.get("recommended_action"),
            prediction_result.get("confidence"),
            remediation_result.get("triggered"),
            learning_strategy_result.get("triggered"),
        )

        return prediction_result

    except Exception as exc:
        logger.exception("Prediction request failed")

        raise HTTPException(
            status_code=500,
            detail=repr(exc),
        ) from exc