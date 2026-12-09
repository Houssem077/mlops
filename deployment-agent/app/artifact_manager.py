import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import AgentConfig
from app.schemas import ArtifactValidation


_REQUIRED_ARTIFACT_KEYS = [
    "pipeline_path",
    "label_encoder_path",
    "metadata_path",
]


class ArtifactManager:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.shared_artifacts_root = Path(
            config.shared_artifacts_root.replace("\\", "/")
        )

    def validate_artifacts(
        self,
        model_record: Dict[str, Any],
    ) -> ArtifactValidation:
        artifacts = self.extract_artifacts(model_record)

        missing_keys = []
        missing_paths = []
        resolved_paths = {}

        for key in _REQUIRED_ARTIFACT_KEYS:
            raw_path = artifacts.get(key)

            if not raw_path:
                missing_keys.append(key)
                continue

            resolved_path = self._resolve_path(str(raw_path))

            if resolved_path is None:
                missing_paths.append(str(raw_path))
                continue

            resolved_paths[key] = str(resolved_path)

        return ArtifactValidation(
            valid=not missing_keys and not missing_paths,
            missing_keys=missing_keys,
            missing_paths=missing_paths,
            resolved_paths=resolved_paths,
        )

    def extract_artifacts(self, model_record: Dict[str, Any]) -> Dict[str, Any]:
        deployment_manifest = model_record.get("deployment_manifest") or {}

        manifest_artifacts = deployment_manifest.get("artifacts") or {}

        if manifest_artifacts:
            return manifest_artifacts

        artifacts = model_record.get("artifacts") or {}

        if artifacts:
            return artifacts

        metadata = model_record.get("metadata") or {}

        return metadata.get("artifacts") or {}

    def build_deployment_manifest(
        self,
        model_record: Dict[str, Any],
        artifact_validation: ArtifactValidation,
    ) -> Dict[str, Any]:
        return {
            "registry_id": model_record.get("id"),
            "model_version": model_record.get("model_version"),
            "model_name": model_record.get("model_name"),
            "status": "ACTIVE",
            "activated_at": datetime.now(timezone.utc).isoformat(),
            "metrics": {
                "accuracy": model_record.get("accuracy"),
                "macro_f1": model_record.get("macro_f1"),
                "weighted_f1": model_record.get("weighted_f1"),
                "dataset_rows": model_record.get("dataset_rows"),
            },
            "artifacts": artifact_validation.resolved_paths,
        }

    def write_deployment_manifest(
        self,
        manifest: Dict[str, Any],
    ) -> Dict[str, Any]:
        manifest_path = Path(
            self.config.deployment_manifest_path.replace("\\", "/")
        )

        manifest_path.parent.mkdir(parents=True, exist_ok=True)

        with open(manifest_path, "w", encoding="utf-8") as file:
            json.dump(manifest, file, indent=2)

        return {
            "written": True,
            "manifest_path": str(manifest_path),
            "manifest": manifest,
        }

    def _resolve_path(self, raw_path: str) -> Optional[Path]:
        normalized_path = raw_path.replace("\\", "/")
        path = Path(normalized_path)

        candidates = []

        if path.is_absolute():
            candidates.append(path)
        else:
            candidates.append(path)
            candidates.append(self.shared_artifacts_root / path)

        for candidate in candidates:
            if candidate.exists():
                return candidate.resolve()

        return None