import pandas as pd

from app.config import AgentConfig
from app.schemas import ConfusionItem, ErrorAnalysis


_EMPTY_VALUES = {"", "NULL", "NONE", "NAN"}


def _normalize_series(series: pd.Series) -> pd.Series:
    return (
        series
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )


class ErrorAnalyzer:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def analyze(self, dataframe: pd.DataFrame) -> ErrorAnalysis:
        if dataframe.empty:
            return ErrorAnalysis(
                total_errors=0,
                top_confusions=[],
                dominant_confusion_rate=0.0,
                errors_concentrated=False,
            )

        data = dataframe.copy()

        data["predicted_action"] = _normalize_series(data["predicted_action"])
        data["validated_action"] = _normalize_series(data["validated_action"])

        valid_mask = ~data["validated_action"].isin(_EMPTY_VALUES)
        data = data[valid_mask]

        if data.empty:
            return ErrorAnalysis(
                total_errors=0,
                top_confusions=[],
                dominant_confusion_rate=0.0,
                errors_concentrated=False,
            )

        errors = data[
            data["predicted_action"] != data["validated_action"]
        ]

        total_errors = len(errors)

        if total_errors == 0:
            return ErrorAnalysis(
                total_errors=0,
                top_confusions=[],
                dominant_confusion_rate=0.0,
                errors_concentrated=False,
            )

        confusion_dataframe = (
            errors
            .groupby(["validated_action", "predicted_action"])
            .size()
            .reset_index(name="count")
            .sort_values(by="count", ascending=False)
        )

        top_confusions = [
            ConfusionItem(
                true_action=str(row["validated_action"]),
                predicted_action=str(row["predicted_action"]),
                count=int(row["count"]),
            )
            for _, row in confusion_dataframe.head(10).iterrows()
        ]

        top_count = int(confusion_dataframe.iloc[0]["count"])
        dominant_confusion_rate = round(top_count / total_errors, 6)

        errors_concentrated = (
            total_errors >= self.config.min_confusion_errors
            and dominant_confusion_rate >= self.config.dominant_confusion_threshold
        )

        return ErrorAnalysis(
            total_errors=total_errors,
            top_confusions=top_confusions,
            dominant_confusion_rate=dominant_confusion_rate,
            errors_concentrated=errors_concentrated,
        )