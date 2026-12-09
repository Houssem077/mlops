from typing import Dict, List, Set

import pandas as pd

from app.config import AgentConfig
from app.schemas import DriftAnalysis


def _normalize_series(series: pd.Series) -> pd.Series:
    return (
        series
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )


class DriftAnalyzer:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def analyze(self, dataframe: pd.DataFrame) -> DriftAnalysis:
        if dataframe.empty:
            return DriftAnalysis(
                drift_detected=False,
                reasons=["No prediction history available."],
                new_predicted_actions=[],
                new_validated_actions=[],
                unknown_categorical_values={},
                numeric_shift_summary={},
            )

        data = dataframe.copy()

        reasons: List[str] = []

        new_predicted_actions = self._detect_new_actions(
            data=data,
            column="predicted_action",
        )

        new_validated_actions = self._detect_new_actions(
            data=data,
            column="validated_action",
        )

        if new_predicted_actions:
            reasons.append(
                f"New predicted actions detected: {new_predicted_actions}"
            )

        if new_validated_actions:
            reasons.append(
                f"New validated actions detected: {new_validated_actions}"
            )

        unknown_categorical_values = self._detect_unknown_categories(data)

        for column, values in unknown_categorical_values.items():
            if values:
                reasons.append(
                    f"Unknown categorical values detected in {column}: {values}"
                )

        numeric_shift_summary = self._analyze_numeric_shift(data)

        shifted_features = [
            feature
            for feature, shift in numeric_shift_summary.items()
            if shift >= self.config.numeric_shift_threshold
        ]

        if shifted_features:
            reasons.append(
                f"Numeric distribution shift detected in: {shifted_features}"
            )

        drift_detected = bool(
            new_predicted_actions
            or new_validated_actions
            or any(unknown_categorical_values.values())
            or shifted_features
        )

        if not reasons:
            reasons.append("No significant drift detected.")

        return DriftAnalysis(
            drift_detected=drift_detected,
            reasons=reasons,
            new_predicted_actions=new_predicted_actions,
            new_validated_actions=new_validated_actions,
            unknown_categorical_values=unknown_categorical_values,
            numeric_shift_summary=numeric_shift_summary,
        )

    def _detect_new_actions(
        self,
        data: pd.DataFrame,
        column: str,
    ) -> List[str]:
        if column not in data.columns:
            return []

        values = set(
            _normalize_series(data[column])
            .replace("", pd.NA)
            .dropna()
            .tolist()
        )

        expected_actions = set(self.config.expected_actions)

        return sorted(list(values - expected_actions))

    def _detect_unknown_categories(
        self,
        data: pd.DataFrame,
    ) -> Dict[str, List[str]]:
        checks = {
            "source": self.config.known_sources,
            "service_name": self.config.known_services,
            "anomaly_type": self.config.known_anomaly_types,
            "severity": self.config.known_severities,
        }

        result: Dict[str, List[str]] = {}

        for column, known_values in checks.items():
            if column not in data.columns or not known_values:
                result[column] = []
                continue

            observed_values: Set[str] = set(
                _normalize_series(data[column])
                .replace("", pd.NA)
                .dropna()
                .tolist()
            )

            result[column] = sorted(
                list(observed_values - set(known_values))
            )

        return result

    def _analyze_numeric_shift(
        self,
        data: pd.DataFrame,
    ) -> Dict[str, float]:
        numeric_columns = [
            "cpu_usage_percent",
            "memory_usage_percent",
            "disk_usage_percent",
            "network_in_kb",
            "network_out_kb",
            "anomaly_duration_sec",
        ]

        available_columns = [
            column
            for column in numeric_columns
            if column in data.columns
        ]

        if len(data) < 20 or not available_columns:
            return {}

        data = data.copy()

        if "created_at" in data.columns:
            data["created_at"] = pd.to_datetime(
                data["created_at"],
                errors="coerce",
            )
            data = data.sort_values(by="created_at", ascending=False)

        recent_size = max(10, int(len(data) * 0.30))

        recent_data = data.head(recent_size)
        baseline_data = data.tail(len(data) - recent_size)

        if baseline_data.empty:
            return {}

        shift_summary: Dict[str, float] = {}

        for column in available_columns:
            recent_values = pd.to_numeric(
                recent_data[column],
                errors="coerce",
            ).dropna()

            baseline_values = pd.to_numeric(
                baseline_data[column],
                errors="coerce",
            ).dropna()

            if recent_values.empty or baseline_values.empty:
                continue

            recent_mean = float(recent_values.mean())
            baseline_mean = float(baseline_values.mean())

            denominator = abs(baseline_mean) + 1e-9

            relative_shift = abs(recent_mean - baseline_mean) / denominator

            shift_summary[column] = round(float(relative_shift), 6)

        return shift_summary