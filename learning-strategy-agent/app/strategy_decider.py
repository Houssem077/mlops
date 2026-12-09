from typing import Optional

from app.config import AgentConfig
from app.schemas import (
    DriftAnalysis,
    ErrorAnalysis,
    LearningStrategyResult,
    ModelMetrics,
)


class StrategyDecider:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def decide(
        self,
        metrics: ModelMetrics,
        error_analysis: ErrorAnalysis,
        drift_analysis: DriftAnalysis,
    ) -> LearningStrategyResult:
        if metrics.total_predictions == 0:
            return self._build_result(
                strategy="INSUFFICIENT_DATA",
                priority="LOW",
                reason="No prediction history is available. The agent cannot evaluate the current model behavior.",
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
            )

        if drift_analysis.new_validated_actions:
            return self._build_result(
                strategy="TRAIN_FROM_SCRATCH",
                priority="HIGH",
                reason=(
                    "New validated actions were detected. This indicates that the "
                    "target space has changed, so a new model version should be "
                    "trained from scratch."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
                requires_training_from_scratch=True,
                recommended_next_model_version=self._next_major_version(),
            )

        if metrics.validated_predictions < self.config.min_validated_samples:
            return self._build_result(
                strategy="NO_RETRAINING_REQUIRED",
                priority="LOW",
                reason=(
                    f"Only {metrics.validated_predictions} validated predictions "
                    f"are available. At least {self.config.min_validated_samples} "
                    "validated samples are recommended before deciding retraining."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
            )

        if (
            error_analysis.errors_concentrated
            and error_analysis.total_errors >= self.config.min_confusion_errors
        ):
            top_confusion = error_analysis.top_confusions[0]

            return self._build_result(
                strategy="LABEL_AUDIT_REQUIRED",
                priority="HIGH",
                reason=(
                    "Errors are concentrated in a dominant confusion: "
                    f"{top_confusion.true_action} was predicted as "
                    f"{top_confusion.predicted_action} in "
                    f"{top_confusion.count} cases. This suggests ambiguous labels "
                    "or unclear business boundaries, so label auditing should be "
                    "performed before retraining."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
                requires_label_audit=True,
            )

        if (
            metrics.error_rate is not None
            and metrics.error_rate >= self.config.high_error_rate_threshold
        ):
            return self._build_result(
                strategy="MODEL_COMPARISON_REQUIRED",
                priority="HIGH",
                reason=(
                    f"The validated error rate is {metrics.error_rate:.2%}, "
                    f"which exceeds the high threshold "
                    f"({self.config.high_error_rate_threshold:.2%}). "
                    "A comparison between multiple model families is recommended."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
                requires_model_comparison=True,
                recommended_next_model_version=self._next_minor_version(),
            )

        if (
            metrics.error_rate is not None
            and metrics.error_rate >= self.config.error_rate_threshold
        ):
            return self._build_result(
                strategy="RETRAIN_WITH_UPDATED_DATASET",
                priority="MEDIUM",
                reason=(
                    f"The validated error rate is {metrics.error_rate:.2%}, "
                    f"which exceeds the retraining threshold "
                    f"({self.config.error_rate_threshold:.2%}). "
                    "Retraining with the updated validated dataset is recommended."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
                requires_retraining=True,
                recommended_next_model_version=self._next_minor_version(),
            )

        if drift_analysis.drift_detected:
            return self._build_result(
                strategy="RETRAIN_WITH_UPDATED_DATASET",
                priority="MEDIUM",
                reason=(
                    "Data drift was detected in recent predictions. Retraining "
                    "with recent validated data is recommended to maintain model relevance."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
                requires_retraining=True,
                recommended_next_model_version=self._next_minor_version(),
            )

        if (
            metrics.low_confidence_rate >= self.config.low_confidence_rate_threshold
            or metrics.ambiguous_rate >= self.config.ambiguous_rate_threshold
        ):
            return self._build_result(
                strategy="RETRAIN_WITH_UPDATED_DATASET",
                priority="MEDIUM",
                reason=(
                    "The model produces too many uncertain decisions. "
                    f"LOW_CONFIDENCE rate = {metrics.low_confidence_rate:.2%}, "
                    f"AMBIGUOUS rate = {metrics.ambiguous_rate:.2%}. "
                    "Retraining with new validated samples is recommended."
                ),
                metrics=metrics,
                error_analysis=error_analysis,
                drift_analysis=drift_analysis,
                requires_retraining=True,
                recommended_next_model_version=self._next_minor_version(),
            )

        return self._build_result(
            strategy="NO_RETRAINING_REQUIRED",
            priority="LOW",
            reason=(
                "The current model behavior is stable. Error rate, uncertainty rate, "
                "and drift indicators are below the configured thresholds."
            ),
            metrics=metrics,
            error_analysis=error_analysis,
            drift_analysis=drift_analysis,
        )

    def _build_result(
        self,
        strategy: str,
        priority: str,
        reason: str,
        metrics: ModelMetrics,
        error_analysis: ErrorAnalysis,
        drift_analysis: DriftAnalysis,
        requires_retraining: bool = False,
        requires_label_audit: bool = False,
        requires_hyperparameter_tuning: bool = False,
        requires_training_from_scratch: bool = False,
        requires_model_comparison: bool = False,
        recommended_next_model_version: Optional[str] = None,
    ) -> LearningStrategyResult:
        return LearningStrategyResult(
            strategy=strategy,
            priority=priority,
            requires_retraining=requires_retraining,
            requires_label_audit=requires_label_audit,
            requires_hyperparameter_tuning=requires_hyperparameter_tuning,
            requires_training_from_scratch=requires_training_from_scratch,
            requires_model_comparison=requires_model_comparison,
            recommended_next_model_version=recommended_next_model_version,
            reason=reason,
            metrics=metrics,
            error_analysis=error_analysis,
            drift_analysis=drift_analysis,
        )

    def _next_minor_version(self) -> str:
        parts = self.config.current_model_version.split(".")

        try:
            major = int(parts[0])
            minor = int(parts[1])
            patch = int(parts[2]) if len(parts) > 2 else 0

            return f"{major}.{minor + 1}.{patch}"
        except (ValueError, IndexError):
            return f"{self.config.current_model_version}.next"

    def _next_major_version(self) -> str:
        parts = self.config.current_model_version.split(".")

        try:
            major = int(parts[0])
            return f"{major + 1}.0.0"
        except (ValueError, IndexError):
            return f"{self.config.current_model_version}.major"