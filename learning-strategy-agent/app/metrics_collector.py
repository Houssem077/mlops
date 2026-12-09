from typing import Dict, Optional

import pandas as pd

from app.schemas import ModelMetrics


_EMPTY_VALUES = {"", "NULL", "NONE", "NAN"}


def _normalize_series(series: pd.Series) -> pd.Series:
    return (
        series
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )


def _valid_action_mask(series: pd.Series) -> pd.Series:
    normalized = _normalize_series(series)
    return ~normalized.isin(_EMPTY_VALUES)


class MetricsCollector:
    def collect(self, dataframe: pd.DataFrame) -> ModelMetrics:
        if dataframe.empty:
            return ModelMetrics(
                total_predictions=0,
                validated_predictions=0,
                error_rate=None,
                low_confidence_count=0,
                ambiguous_count=0,
                confident_count=0,
                low_confidence_rate=0.0,
                ambiguous_rate=0.0,
                confident_rate=0.0,
                predicted_action_distribution={},
                validated_action_distribution={},
            )

        data = dataframe.copy()

        data["predicted_action"] = _normalize_series(data["predicted_action"])
        data["validated_action"] = _normalize_series(data["validated_action"])
        data["decision_status"] = _normalize_series(data["decision_status"])

        total_predictions = len(data)

        validated_mask = _valid_action_mask(data["validated_action"])
        validated_data = data[validated_mask]

        validated_predictions = len(validated_data)

        error_rate: Optional[float] = None

        if validated_predictions > 0:
            error_count = (
                validated_data["predicted_action"]
                != validated_data["validated_action"]
            ).sum()
            error_rate = round(float(error_count / validated_predictions), 6)

        low_confidence_count = int(
            (data["decision_status"] == "LOW_CONFIDENCE").sum()
        )
        ambiguous_count = int(
            (data["decision_status"] == "AMBIGUOUS").sum()
        )
        confident_count = int(
            (data["decision_status"] == "CONFIDENT").sum()
        )

        predicted_distribution = (
            data["predicted_action"]
            .value_counts()
            .to_dict()
        )

        validated_distribution = (
            validated_data["validated_action"]
            .value_counts()
            .to_dict()
        )

        return ModelMetrics(
            total_predictions=total_predictions,
            validated_predictions=validated_predictions,
            error_rate=error_rate,
            low_confidence_count=low_confidence_count,
            ambiguous_count=ambiguous_count,
            confident_count=confident_count,
            low_confidence_rate=round(low_confidence_count / total_predictions, 6),
            ambiguous_rate=round(ambiguous_count / total_predictions, 6),
            confident_rate=round(confident_count / total_predictions, 6),
            predicted_action_distribution={
                str(key): int(value)
                for key, value in predicted_distribution.items()
            },
            validated_action_distribution={
                str(key): int(value)
                for key, value in validated_distribution.items()
            },
        )