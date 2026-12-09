from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


LearningStrategy = Literal[
    "NO_RETRAINING_REQUIRED",
    "RETRAIN_WITH_UPDATED_DATASET",
    "LABEL_AUDIT_REQUIRED",
    "HYPERPARAMETER_TUNING_REQUIRED",
    "TRAIN_FROM_SCRATCH",
    "MODEL_COMPARISON_REQUIRED",
    "INSUFFICIENT_DATA",
]

Priority = Literal["LOW", "MEDIUM", "HIGH"]


class AnalyzeStrategyRequest(BaseModel):
    model_version: Optional[str] = None
    max_rows: Optional[int] = Field(default=None, ge=1)


class ModelMetrics(BaseModel):
    total_predictions: int
    validated_predictions: int

    error_rate: Optional[float]

    low_confidence_count: int
    ambiguous_count: int
    confident_count: int

    low_confidence_rate: float
    ambiguous_rate: float
    confident_rate: float

    predicted_action_distribution: Dict[str, int]
    validated_action_distribution: Dict[str, int]


class ConfusionItem(BaseModel):
    true_action: str
    predicted_action: str
    count: int


class ErrorAnalysis(BaseModel):
    total_errors: int
    top_confusions: List[ConfusionItem]
    dominant_confusion_rate: float
    errors_concentrated: bool


class DriftAnalysis(BaseModel):
    drift_detected: bool
    reasons: List[str]

    new_predicted_actions: List[str]
    new_validated_actions: List[str]

    unknown_categorical_values: Dict[str, List[str]]
    numeric_shift_summary: Dict[str, float]


class LearningStrategyResult(BaseModel):
    strategy: LearningStrategy
    priority: Priority

    requires_retraining: bool
    requires_label_audit: bool
    requires_hyperparameter_tuning: bool
    requires_training_from_scratch: bool
    requires_model_comparison: bool

    recommended_next_model_version: Optional[str]

    reason: str

    metrics: ModelMetrics
    error_analysis: ErrorAnalysis
    drift_analysis: DriftAnalysis
    
    retrain_trigger_result: Optional[Dict[str, object]] = None