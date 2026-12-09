from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


RetrainingStrategy = Literal[
    "RETRAIN_WITH_UPDATED_DATASET",
    "HYPERPARAMETER_TUNING_REQUIRED",
    "TRAIN_FROM_SCRATCH",
    "MODEL_COMPARISON_REQUIRED",
]


class RetrainRequest(BaseModel):
    strategy: RetrainingStrategy = "RETRAIN_WITH_UPDATED_DATASET"

    current_model_version: Optional[str] = None
    next_model_version: Optional[str] = None

    max_rows: Optional[int] = Field(default=None, ge=1)
    min_validated_samples: Optional[int] = Field(default=None, ge=1)

    test_size: Optional[float] = Field(default=None, gt=0.0, lt=0.9)
    random_state: Optional[int] = None

    enable_model_comparison: Optional[bool] = None
    save_artifacts: bool = True


class DatasetSummary(BaseModel):
    total_rows_loaded: int
    total_rows_used: int
    class_distribution: Dict[str, int]
    feature_count: int
    classes: List[str]


class ModelEvaluation(BaseModel):
    accuracy: float
    macro_f1: float
    weighted_f1: float
    mean_confidence: float
    median_confidence: float
    mean_margin: float
    median_margin: float
    classification_report: Dict[str, Any]
    confusion_matrix: List[List[int]]
    error_summary: List[Dict[str, Any]]


class TrainingCandidateResult(BaseModel):
    model_name: str
    training_time_sec: float
    evaluation: ModelEvaluation


class RetrainResponse(BaseModel):
    status: str
    message: str

    strategy: str
    current_model_version: str
    candidate_model_version: str

    selected_model_name: Optional[str]
    dataset_summary: Optional[DatasetSummary]

    candidates: List[TrainingCandidateResult]

    selected_evaluation: Optional[ModelEvaluation]

    artifacts: Dict[str, Any]
    registry_insert: Dict[str, Any]
    promotion_trigger_result: Optional[Dict[str, Any]] = None