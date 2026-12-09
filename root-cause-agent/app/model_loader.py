import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import joblib
import numpy as np
import pandas as pd

from app.feature_engineering import ALL_FEATURES, prepare_features
from app.llm_explainer import LLMExplainer


logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_MODELS_DIR = Path(
    os.getenv("MODEL_DIR", str(BASE_DIR / "models_v5"))
)

DEFAULT_PIPELINE_PATH = DEFAULT_MODELS_DIR / "incident_pipeline_extratrees.joblib"
DEFAULT_ENCODER_PATH = DEFAULT_MODELS_DIR / "label_encoder_extratrees.joblib"
DEFAULT_METADATA_PATH = DEFAULT_MODELS_DIR / "model_metadata_extratrees.json"

_pipeline = None
_label_encoder = None
_metadata: Dict[str, Any] = {}
_runtime_info: Dict[str, Any] = {}
_llm_explainer: Optional[LLMExplainer] = None


def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {"true", "1", "yes", "y"}


def _normalize_path(path_value: str) -> Path:
    return Path(str(path_value).replace("\\", "/"))


def _load_json_file(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def _resolve_model_paths_from_manifest() -> Optional[Tuple[Path, Path, Path, Dict[str, Any]]]:
    manifest_path_value = os.getenv("DEPLOYMENT_MANIFEST_PATH")

    if not manifest_path_value:
        logger.warning("DEPLOYMENT_MANIFEST_PATH is not configured.")
        return None

    manifest_path = _normalize_path(manifest_path_value)

    if not manifest_path.exists():
        logger.warning("Deployment manifest not found: %s", manifest_path)
        return None

    manifest = _load_json_file(manifest_path)

    if str(manifest.get("status", "")).upper() != "ACTIVE":
        logger.warning(
            "Deployment manifest exists but model status is not ACTIVE: %s",
            manifest.get("status"),
        )
        return None

    artifacts = manifest.get("artifacts") or {}

    pipeline_path = artifacts.get("pipeline_path")
    label_encoder_path = artifacts.get("label_encoder_path")
    metadata_path = artifacts.get("metadata_path")

    if not pipeline_path or not label_encoder_path or not metadata_path:
        logger.warning("Deployment manifest artifacts are incomplete.")
        return None

    pipeline_path = _normalize_path(pipeline_path)
    label_encoder_path = _normalize_path(label_encoder_path)
    metadata_path = _normalize_path(metadata_path)

    missing_paths = [
        str(path)
        for path in [pipeline_path, label_encoder_path, metadata_path]
        if not path.exists()
    ]

    if missing_paths:
        logger.warning("Some deployment artifacts are missing: %s", missing_paths)
        return None

    return pipeline_path, label_encoder_path, metadata_path, manifest


def _resolve_default_model_paths() -> Tuple[Path, Path, Path, Dict[str, Any]]:
    return (
        DEFAULT_PIPELINE_PATH,
        DEFAULT_ENCODER_PATH,
        DEFAULT_METADATA_PATH,
        {},
    )


def _resolve_model_paths() -> Tuple[Path, Path, Path, Dict[str, Any], str]:
    use_manifest = _get_bool("USE_DEPLOYMENT_MANIFEST", default=False)

    if use_manifest:
        manifest_result = _resolve_model_paths_from_manifest()

        if manifest_result is not None:
            pipeline_path, encoder_path, metadata_path, manifest = manifest_result
            return (
                pipeline_path,
                encoder_path,
                metadata_path,
                manifest,
                "deployment_manifest",
            )

        logger.warning(
            "Deployment manifest loading failed. Falling back to default local model."
        )

    pipeline_path, encoder_path, metadata_path, manifest = _resolve_default_model_paths()

    return (
        pipeline_path,
        encoder_path,
        metadata_path,
        manifest,
        "default_local_model",
    )


def load_models(force_reload: bool = False) -> None:
    global _pipeline, _label_encoder, _metadata, _runtime_info

    if not force_reload and _pipeline is not None and _label_encoder is not None:
        return

    pipeline_path, encoder_path, metadata_path, manifest, model_source = (
        _resolve_model_paths()
    )

    if not pipeline_path.exists():
        raise FileNotFoundError(f"Model pipeline not found: {pipeline_path}")

    if not encoder_path.exists():
        raise FileNotFoundError(f"Label encoder not found: {encoder_path}")

    if not metadata_path.exists():
        raise FileNotFoundError(f"Model metadata not found: {metadata_path}")

    # Load only trusted model artifacts (joblib uses pickle).
    new_metadata = _load_json_file(metadata_path)
    if new_metadata.get("prediction_returns_labels") is True:
        contract_path = metadata_path.parent / "feature_contract.json"
        if not contract_path.is_file():
            raise ValueError(f"Feature contract missing: {contract_path}")
        contract = _load_json_file(contract_path)
        if contract.get("input_features_after_engineering") != ALL_FEATURES:
            raise ValueError("Feature order mismatch between Extra Trees artifact and Root Cause")

    new_pipeline = joblib.load(pipeline_path)
    new_encoder = joblib.load(encoder_path)
    if not hasattr(new_pipeline, "classes_"):
        raise ValueError("Pipeline has no classes_")
    if new_metadata.get("prediction_returns_labels") is True:
        actual = [str(v) for v in new_pipeline.classes_]
        if actual != list(new_metadata.get("classes") or []):
            raise ValueError("Model classes differ from exported metadata")

    # Commit atomically after full validation; keep previously loaded model if reload fails.
    _pipeline, _label_encoder, _metadata = new_pipeline, new_encoder, new_metadata

    if manifest:
        _metadata["model_version"] = manifest.get(
            "model_version",
            _metadata.get("model_version", "unknown"),
        )
        _metadata["model_name"] = manifest.get(
            "model_name",
            _metadata.get("model_name", "unknown"),
        )

    _runtime_info = {
        "model_loaded": True,
        "model_source": model_source,
        "deployment_manifest_loaded": model_source == "deployment_manifest",
        "pipeline_path": str(pipeline_path),
        "label_encoder_path": str(encoder_path),
        "metadata_path": str(metadata_path),
        "manifest_model_version": manifest.get("model_version") if manifest else None,
        "manifest_model_name": manifest.get("model_name") if manifest else None,
        "manifest_status": manifest.get("status") if manifest else None,
    }

    logger.info(
        "Model loaded successfully. source=%s version=%s name=%s",
        model_source,
        _metadata.get("model_version"),
        _metadata.get("model_name"),
    )


def reload_models() -> Dict[str, Any]:
    load_models(force_reload=True)

    return {
        "reloaded": True,
        "metadata": get_model_metadata(),
        "runtime_info": get_model_runtime_info(),
    }


def get_model_metadata() -> Dict[str, Any]:
    return _metadata


def get_model_runtime_info() -> Dict[str, Any]:
    return _runtime_info


def get_decision_status(confidence: float, margin: float) -> str:
    if confidence < 0.60 or margin < 0.20:
        return "LOW_CONFIDENCE"

    if confidence < 0.80 or margin < 0.40:
        return "AMBIGUOUS"

    return "CONFIDENT"


def _get_llm_explainer() -> LLMExplainer:
    global _llm_explainer

    if _llm_explainer is None:
        _llm_explainer = LLMExplainer()

    return _llm_explainer


def _get_model_classes(probabilities: np.ndarray) -> np.ndarray:
    if _pipeline is not None and hasattr(_pipeline, "classes_"):
        return np.array(_pipeline.classes_)

    if _pipeline is not None and hasattr(_pipeline, "named_steps"):
        classifier = _pipeline.named_steps.get("classifier")

        if classifier is not None and hasattr(classifier, "classes_"):
            return np.array(classifier.classes_)

    return np.arange(len(probabilities))


def _decode_model_classes(raw_classes: np.ndarray) -> np.ndarray:
    """v5 predicts action strings; v4 predicts integer-encoded labels."""
    values = np.asarray(raw_classes)
    if _metadata.get("prediction_returns_labels") is True or values.dtype.kind in ("U", "S", "O"):
        return np.array([str(v) for v in values], dtype=str)
    if _label_encoder is None:
        raise RuntimeError("Integer-class model requires label encoder")
    return np.asarray(_label_encoder.inverse_transform(values.astype(int)), dtype=str)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_upper(value: Any) -> str:
    return str(value or "").strip().upper()


def generate_controlled_explanation(
    incident: Dict[str, Any],
    recommended_action: str,
    confidence: float,
    margin: float,
) -> str:
    severity = _safe_upper(incident.get("severity"))
    anomaly_type = _safe_upper(incident.get("anomaly_type"))

    cpu = _safe_float(incident.get("cpu_usage_percent"))
    memory = _safe_float(incident.get("memory_usage_percent"))
    disk = _safe_float(incident.get("disk_usage_percent"))

    network_in = _safe_float(incident.get("network_in_kb"))
    network_out = _safe_float(incident.get("network_out_kb"))
    network_total = network_in + network_out
    network_total_mb = network_total / 1024.0

    duration = _safe_float(incident.get("anomaly_duration_sec"))
    network_ratio = network_out / (network_in + 1.0)

    signals = []

    if severity:
        signals.append(f"severity is {severity}")

    if anomaly_type:
        signals.append(f"anomaly type is {anomaly_type}")

    if cpu >= 85:
        signals.append(f"CPU usage is high at {cpu:.2f}%")

    if memory >= 85:
        signals.append(f"memory usage is high at {memory:.2f}%")

    if disk >= 85:
        signals.append(f"disk usage is high at {disk:.2f}%")
    elif disk >= 80:
        signals.append(f"disk usage is elevated at {disk:.2f}%")

    if network_total >= 20000:
        signals.append(
            f"network traffic is above 20 MB ({network_total_mb:.2f} MB)"
        )
    elif network_total >= 15000:
        signals.append(
            f"network traffic is moderately elevated ({network_total_mb:.2f} MB)"
        )

    if network_ratio >= 10:
        signals.append(f"outbound traffic ratio is very high ({network_ratio:.2f})")
    elif network_ratio >= 5:
        signals.append(f"outbound traffic ratio is elevated ({network_ratio:.2f})")

    if duration >= 300:
        signals.append(f"the anomaly duration is long ({int(duration)} seconds)")
    elif duration < 30:
        signals.append(f"the anomaly duration is very short ({int(duration)} seconds)")

    if not signals:
        signals.append("no dominant critical signal was detected")

    return (
        f"The model recommends {recommended_action} because "
        f"{', '.join(signals)}. The confidence is {confidence:.4f} "
        f"with a decision margin of {margin:.4f}."
    )


def predict_action(incident: Dict[str, Any]) -> Dict[str, Any]:
    if _pipeline is None or _label_encoder is None:
        load_models()

    input_dataframe = pd.DataFrame([incident])
    features_dataframe = prepare_features(input_dataframe)

    probabilities_array = _pipeline.predict_proba(features_dataframe)[0]

    model_classes = _get_model_classes(probabilities_array)
    action_labels = _decode_model_classes(model_classes)

    sorted_indexes = np.argsort(probabilities_array)[::-1]

    top_index = int(sorted_indexes[0])
    second_index = int(sorted_indexes[1]) if len(sorted_indexes) > 1 else None

    recommended_action = str(action_labels[top_index])
    confidence = float(probabilities_array[top_index])

    if second_index is not None:
        second_action = str(action_labels[second_index])
        second_probability = float(probabilities_array[second_index])
    else:
        second_action = None
        second_probability = 0.0

    margin = confidence - second_probability
    decision_status = get_decision_status(confidence, margin)

    probabilities = {
        str(action): round(float(probability), 6)
        for action, probability in zip(action_labels, probabilities_array)
    }

    fallback_explanation = generate_controlled_explanation(
        incident=incident,
        recommended_action=recommended_action,
        confidence=confidence,
        margin=margin,
    )

    prediction_context = {
        "recommended_action": recommended_action,
        "confidence": round(confidence, 6),
        "decision_status": decision_status,
        "second_action": second_action,
        "second_probability": round(second_probability, 6),
        "margin": round(margin, 6),
        "probabilities": probabilities,
    }

    explanation = _get_llm_explainer().generate(
        incident=incident,
        prediction=prediction_context,
        fallback_explanation=fallback_explanation,
    )

    return {
        "recommended_action": recommended_action,
        "confidence": round(confidence, 6),
        "decision_status": decision_status,
        "second_action": second_action,
        "second_probability": round(second_probability, 6),
        "margin": round(margin, 6),
        "probabilities": probabilities,
        "model_version": _metadata.get("model_version", "unknown"),
        "model_name": _metadata.get("model_name", "unknown"),
        "explanation": explanation,
    }
