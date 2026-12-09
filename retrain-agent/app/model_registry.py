import json
import os
from pathlib import Path
from typing import Any, Dict

import joblib

from app.config import AgentConfig
from app.dataset_builder import PreparedDataset
from app.database import DatabaseRepository


class ModelRegistry:
    def __init__(
        self,
        config: AgentConfig,
        repository: DatabaseRepository,
    ) -> None:
        self.config = config
        self.repository = repository

    def save_candidate_model(
        self,
        model_version: str,
        strategy: str,
        selected_candidate: Dict[str, Any],
        dataset: PreparedDataset,
        candidates_metadata: list,
    ) -> Dict[str, Any]:
        safe_version = model_version.replace(".", "_")

        model_dir = Path(self.config.artifacts_dir) / f"model_{safe_version}"
        model_dir.mkdir(parents=True, exist_ok=True)

        pipeline_path = model_dir / f"incident_pipeline_{safe_version}.joblib"
        encoder_path = model_dir / f"label_encoder_{safe_version}.joblib"
        metadata_path = model_dir / f"model_metadata_{safe_version}.json"

        selected_evaluation = selected_candidate["evaluation"]

        metadata = {
            "model_version": model_version,
            "model_name": selected_candidate["model_name"],
            "strategy": strategy,
            "training_mode": "RETRAIN_AGENT",
            "business_rules_enabled": False,

            "accuracy": selected_evaluation.accuracy,
            "macro_f1": selected_evaluation.macro_f1,
            "weighted_f1": selected_evaluation.weighted_f1,
            "mean_confidence": selected_evaluation.mean_confidence,
            "median_confidence": selected_evaluation.median_confidence,
            "mean_margin": selected_evaluation.mean_margin,
            "median_margin": selected_evaluation.median_margin,

            "classes": dataset.classes,
            "class_distribution": dataset.class_distribution,
            "total_rows_loaded": dataset.total_rows_loaded,
            "total_rows_used": dataset.total_rows_used,
            "feature_count": dataset.feature_count,

            "selected_model": selected_candidate["model_name"],
            "candidates": candidates_metadata,

            "artifacts": {
                "pipeline_path": str(pipeline_path),
                "label_encoder_path": str(encoder_path),
                "metadata_path": str(metadata_path),
            },
        }

        joblib.dump(selected_candidate["pipeline"], pipeline_path)
        joblib.dump(dataset.label_encoder, encoder_path)

        with open(metadata_path, "w", encoding="utf-8") as file:
            json.dump(metadata, file, indent=2)

        artifacts = {
            "pipeline_path": str(pipeline_path),
            "label_encoder_path": str(encoder_path),
            "metadata_path": str(metadata_path),
            "model_dir": str(model_dir),
        }

        registry_insert = self.repository.insert_model_registry_record(
            model_version=model_version,
            model_name=selected_candidate["model_name"],
            strategy=strategy,
            status="CANDIDATE",
            accuracy=selected_evaluation.accuracy,
            macro_f1=selected_evaluation.macro_f1,
            weighted_f1=selected_evaluation.weighted_f1,
            dataset_rows=dataset.total_rows_used,
            artifacts=artifacts,
            metadata=metadata,
        )

        return {
            "artifacts": artifacts,
            "metadata": metadata,
            "registry_insert": registry_insert,
        }