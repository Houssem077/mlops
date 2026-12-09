from typing import List

import pandas as pd


CATEGORICAL_FEATURES: List[str] = [
    "source",
    "service_name",
    "anomaly_type",
    "severity",
    "error_code",
]

BASE_NUMERICAL_FEATURES: List[str] = [
    "cpu_usage_percent",
    "memory_usage_percent",
    "disk_usage_percent",
    "network_in_kb",
    "network_out_kb",
    "anomaly_duration_sec",
]

ENGINEERED_NUMERICAL_FEATURES: List[str] = [
    "network_total_kb",
    "network_out_ratio",
    "resource_pressure",
    "severity_score",
    "cpu_critical",
    "memory_critical",
    "disk_critical",
    "network_over_20mb",
    "outbound_ratio_high",
    "outbound_ratio_critical",
    "very_short_duration",
    "short_duration",
    "long_duration",
    "critical_severity",
    "high_or_critical_severity",
    "max_resource_usage",
    "min_resource_usage",
    "resource_usage_range",
    "cpu_memory_gap",
    "cpu_disk_gap",
    "memory_disk_gap",
]

NUMERICAL_FEATURES: List[str] = (
    BASE_NUMERICAL_FEATURES + ENGINEERED_NUMERICAL_FEATURES
)

ALL_FEATURES: List[str] = CATEGORICAL_FEATURES + NUMERICAL_FEATURES

REQUIRED_NUMERICAL_COLUMNS: List[str] = BASE_NUMERICAL_FEATURES


def normalize_input_values(dataframe: pd.DataFrame) -> pd.DataFrame:
    dataframe = dataframe.copy()

    missing_numerical_columns = [
        column
        for column in REQUIRED_NUMERICAL_COLUMNS
        if column not in dataframe.columns
    ]

    if missing_numerical_columns:
        raise ValueError(
            f"Missing required numerical columns: {missing_numerical_columns}"
        )

    for column in CATEGORICAL_FEATURES:
        if column not in dataframe.columns:
            dataframe[column] = "UNKNOWN"

        dataframe[column] = (
            dataframe[column]
            .fillna("UNKNOWN")
            .astype(str)
            .str.strip()
            .str.upper()
        )

        dataframe.loc[dataframe[column] == "", column] = "UNKNOWN"
        dataframe.loc[
            dataframe[column].isin(["NULL", "NONE", "NAN"]),
            column,
        ] = "UNKNOWN"

    for column in BASE_NUMERICAL_FEATURES:
        dataframe[column] = pd.to_numeric(
            dataframe[column],
            errors="coerce",
        ).fillna(0.0)

    return dataframe


def add_engineered_features(dataframe: pd.DataFrame) -> pd.DataFrame:
    dataframe = normalize_input_values(dataframe)

    dataframe["network_total_kb"] = (
        dataframe["network_in_kb"] + dataframe["network_out_kb"]
    )

    dataframe["network_out_ratio"] = (
        dataframe["network_out_kb"] / (dataframe["network_in_kb"] + 1.0)
    )

    dataframe["resource_pressure"] = (
        dataframe["cpu_usage_percent"]
        + dataframe["memory_usage_percent"]
        + dataframe["disk_usage_percent"]
    ) / 3.0

    severity_scores = {
        "LOW": 1,
        "MEDIUM": 2,
        "HIGH": 3,
        "CRITICAL": 4,
    }

    dataframe["severity_score"] = (
        dataframe["severity"]
        .map(severity_scores)
        .fillna(0)
    )

    dataframe["cpu_critical"] = (
        dataframe["cpu_usage_percent"] >= 85
    ).astype(int)

    dataframe["memory_critical"] = (
        dataframe["memory_usage_percent"] >= 85
    ).astype(int)

    dataframe["disk_critical"] = (
        dataframe["disk_usage_percent"] >= 85
    ).astype(int)

    dataframe["network_over_20mb"] = (
        dataframe["network_total_kb"] >= 20000
    ).astype(int)

    dataframe["outbound_ratio_high"] = (
        dataframe["network_out_ratio"] >= 5
    ).astype(int)

    dataframe["outbound_ratio_critical"] = (
        dataframe["network_out_ratio"] >= 10
    ).astype(int)

    dataframe["very_short_duration"] = (
        dataframe["anomaly_duration_sec"] < 30
    ).astype(int)

    dataframe["short_duration"] = (
        dataframe["anomaly_duration_sec"] < 120
    ).astype(int)

    dataframe["long_duration"] = (
        dataframe["anomaly_duration_sec"] >= 300
    ).astype(int)

    dataframe["critical_severity"] = (
        dataframe["severity"] == "CRITICAL"
    ).astype(int)

    dataframe["high_or_critical_severity"] = (
        dataframe["severity"].isin(["HIGH", "CRITICAL"])
    ).astype(int)

    resource_columns = [
        "cpu_usage_percent",
        "memory_usage_percent",
        "disk_usage_percent",
    ]

    dataframe["max_resource_usage"] = dataframe[resource_columns].max(axis=1)
    dataframe["min_resource_usage"] = dataframe[resource_columns].min(axis=1)

    dataframe["resource_usage_range"] = (
        dataframe["max_resource_usage"] - dataframe["min_resource_usage"]
    )

    dataframe["cpu_memory_gap"] = (
        dataframe["cpu_usage_percent"] - dataframe["memory_usage_percent"]
    )

    dataframe["cpu_disk_gap"] = (
        dataframe["cpu_usage_percent"] - dataframe["disk_usage_percent"]
    )

    dataframe["memory_disk_gap"] = (
        dataframe["memory_usage_percent"] - dataframe["disk_usage_percent"]
    )

    return dataframe


def prepare_features(dataframe: pd.DataFrame) -> pd.DataFrame:
    dataframe = add_engineered_features(dataframe)

    missing_features = [
        feature
        for feature in ALL_FEATURES
        if feature not in dataframe.columns
    ]

    if missing_features:
        raise ValueError(f"Missing engineered features: {missing_features}")

    return dataframe[ALL_FEATURES].copy()