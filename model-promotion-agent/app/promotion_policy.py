from typing import Any, Dict, Optional

from app.config import AgentConfig
from app.schemas import (
    ArtifactValidation,
    ModelRegistryRecord,
    PromotionEvaluation,
)


class PromotionPolicy:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def evaluate(
        self,
        candidate: Dict[str, Any],
        baseline: Optional[Dict[str, Any]],
        artifact_validation: ArtifactValidation,
        force: bool = False,
    ) -> PromotionEvaluation:
        reasons = []
        warnings = []
        metrics_delta = {
            "accuracy_delta": None,
            "macro_f1_delta": None,
            "weighted_f1_delta": None,
        }

        approved = True

        candidate_status = str(candidate.get("status") or "").upper()

        if candidate_status not in {"CANDIDATE", "APPROVED"}:
            approved = False
            reasons.append(
                f"Model status must be CANDIDATE or APPROVED, found {candidate_status}."
            )

        if not artifact_validation.valid:
            approved = False
            reasons.append("Required model artifacts are missing.")

        candidate_accuracy = self._safe_float(candidate.get("accuracy"))
        candidate_macro_f1 = self._safe_float(candidate.get("macro_f1"))
        candidate_weighted_f1 = self._safe_float(candidate.get("weighted_f1"))

        if candidate_accuracy is None:
            approved = False
            reasons.append("Candidate accuracy is missing.")
        elif candidate_accuracy < self.config.min_acceptable_accuracy:
            approved = False
            reasons.append(
                f"Candidate accuracy {candidate_accuracy:.4f} is below "
                f"the minimum {self.config.min_acceptable_accuracy:.4f}."
            )

        if candidate_macro_f1 is None:
            approved = False
            reasons.append("Candidate macro F1 is missing.")
        elif candidate_macro_f1 < self.config.min_acceptable_macro_f1:
            approved = False
            reasons.append(
                f"Candidate macro F1 {candidate_macro_f1:.4f} is below "
                f"the minimum {self.config.min_acceptable_macro_f1:.4f}."
            )

        if baseline is not None:
            baseline_accuracy = self._safe_float(baseline.get("accuracy"))
            baseline_macro_f1 = self._safe_float(baseline.get("macro_f1"))
            baseline_weighted_f1 = self._safe_float(baseline.get("weighted_f1"))

            if candidate_accuracy is not None and baseline_accuracy is not None:
                metrics_delta["accuracy_delta"] = round(
                    candidate_accuracy - baseline_accuracy,
                    6,
                )

            if candidate_macro_f1 is not None and baseline_macro_f1 is not None:
                macro_delta = candidate_macro_f1 - baseline_macro_f1
                metrics_delta["macro_f1_delta"] = round(macro_delta, 6)

                if macro_delta < -self.config.max_allowed_macro_f1_drop:
                    approved = False
                    reasons.append(
                        f"Candidate macro F1 drop is too high: {macro_delta:.4f}."
                    )

            if (
                candidate_weighted_f1 is not None
                and baseline_weighted_f1 is not None
            ):
                weighted_delta = candidate_weighted_f1 - baseline_weighted_f1
                metrics_delta["weighted_f1_delta"] = round(weighted_delta, 6)

                if weighted_delta < -self.config.max_allowed_weighted_f1_drop:
                    approved = False
                    reasons.append(
                        f"Candidate weighted F1 drop is too high: "
                        f"{weighted_delta:.4f}."
                    )

        else:
            warnings.append(
                "No active baseline model was found. "
                "The decision is based only on candidate thresholds."
            )

        if force:
            warnings.append(
                "Force mode is enabled. Metric-based rejection is ignored, "
                "but artifact validation is still required."
            )

            approved = artifact_validation.valid

            if not artifact_validation.valid:
                reasons = ["Force mode cannot promote a model with missing artifacts."]
            else:
                reasons = ["Promotion accepted using force mode."]

        if approved and not reasons:
            reasons.append("Candidate model satisfies the promotion policy.")

        return PromotionEvaluation(
            approved=approved,
            force_used=force,
            candidate=ModelRegistryRecord(**candidate),
            baseline=ModelRegistryRecord(**baseline) if baseline else None,
            artifact_validation=artifact_validation,
            metrics_delta=metrics_delta,
            reasons=reasons,
            warnings=warnings,
        )

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if value is None:
            return None

        try:
            return float(value)
        except (TypeError, ValueError):
            return None