from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

from app.schemas import ModelEvaluation


class ModelEvaluator:
    def evaluate(
        self,
        pipeline,
        X_test,
        y_test,
        label_encoder,
    ) -> ModelEvaluation:
        y_pred = pipeline.predict(X_test)
        y_proba = pipeline.predict_proba(X_test)

        accuracy = accuracy_score(y_test, y_pred)
        macro_f1 = f1_score(y_test, y_pred, average="macro")
        weighted_f1 = f1_score(y_test, y_pred, average="weighted")

        sorted_proba = np.sort(y_proba, axis=1)
        top_1 = sorted_proba[:, -1]

        if y_proba.shape[1] > 1:
            top_2 = sorted_proba[:, -2]
        else:
            top_2 = np.zeros_like(top_1)

        margins = top_1 - top_2

        y_test_labels = label_encoder.inverse_transform(y_test)
        y_pred_labels = label_encoder.inverse_transform(y_pred)

        report_dict = classification_report(
            y_test,
            y_pred,
            target_names=label_encoder.classes_,
            output_dict=True,
            zero_division=0,
        )

        conf_matrix = confusion_matrix(y_test, y_pred)

        error_summary = self._build_error_summary(
            y_test_labels=y_test_labels,
            y_pred_labels=y_pred_labels,
        )

        return ModelEvaluation(
            accuracy=round(float(accuracy), 6),
            macro_f1=round(float(macro_f1), 6),
            weighted_f1=round(float(weighted_f1), 6),
            mean_confidence=round(float(top_1.mean()), 6),
            median_confidence=round(float(np.median(top_1)), 6),
            mean_margin=round(float(margins.mean()), 6),
            median_margin=round(float(np.median(margins)), 6),
            classification_report=report_dict,
            confusion_matrix=conf_matrix.astype(int).tolist(),
            error_summary=error_summary,
        )

    @staticmethod
    def _build_error_summary(
        y_test_labels,
        y_pred_labels,
    ) -> List[Dict[str, Any]]:
        errors_df = pd.DataFrame(
            {
                "true_action": y_test_labels,
                "predicted_action": y_pred_labels,
            }
        )

        errors_df = errors_df[
            errors_df["true_action"] != errors_df["predicted_action"]
        ]

        if errors_df.empty:
            return []

        summary_df = (
            errors_df
            .groupby(["true_action", "predicted_action"])
            .size()
            .reset_index(name="count")
            .sort_values(by="count", ascending=False)
        )

        return [
            {
                "true_action": str(row["true_action"]),
                "predicted_action": str(row["predicted_action"]),
                "count": int(row["count"]),
            }
            for _, row in summary_df.iterrows()
        ]