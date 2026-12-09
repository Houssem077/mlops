from dataclasses import dataclass
from typing import Dict, List

import pandas as pd
from sklearn.preprocessing import LabelEncoder

from app.feature_engineering import ALL_FEATURES, prepare_features


_EMPTY_VALUES = {"", "NULL", "NONE", "NAN", "UNKNOWN", "N/A", "NAT"}
_ALLOWED_ACTIONS = {
    "RESTART_SERVICE", "RESTART_POD", "CLEAN_DISK",
    "SCALE_RESOURCES", "SCALE_SERVICE", "ALERT_ADMIN", "NO_ACTION",
}
_TRUSTED_PROVENANCE = {"HUMAN_VERIFIED", "CONTROLLED_EXPERIMENT"}
_REQUIRED_TEXT_COLUMNS = (
    "incident_id", "evidence_reference", "validated_by", "error_code",
    "target_kind", "target_service_name",
)
_REQUIRED_VERIFICATION_COLUMNS = set(_REQUIRED_TEXT_COLUMNS) | {
    "validated_action", "label_provenance", "validated_at",
}


@dataclass
class PreparedDataset:
    X: pd.DataFrame
    y_encoded: List[int]
    y_labels: pd.Series
    label_encoder: LabelEncoder
    class_distribution: Dict[str, int]
    classes: List[str]
    total_rows_loaded: int
    total_rows_used: int
    feature_count: int


class DatasetBuilder:
    def __init__(self, min_validated_samples: int, min_samples_per_class: int) -> None:
        self.min_validated_samples = min_validated_samples
        self.min_samples_per_class = min_samples_per_class

    def build(self, dataframe: pd.DataFrame) -> PreparedDataset:
        total_rows_loaded = len(dataframe)
        if dataframe.empty:
            raise ValueError("No validated prediction history rows were found.")
        if not dataframe.columns.is_unique:
            raise ValueError("Duplicate input column names.")

        missing = _REQUIRED_VERIFICATION_COLUMNS - set(dataframe.columns)
        if missing:
            raise ValueError(f"Missing verification columns: {sorted(missing)}")

        data = dataframe.copy()
        data["validated_action"] = (
            data["validated_action"].fillna("").astype(str).str.strip().str.upper()
        )
        provenance = data["label_provenance"].fillna("").astype(str).str.strip()
        valid = data["validated_action"].isin(_ALLOWED_ACTIONS)
        valid &= provenance.isin(_TRUSTED_PROVENANCE)
        for column in _REQUIRED_TEXT_COLUMNS:
            values = data[column].fillna("").astype(str).str.strip().str.upper()
            valid &= ~values.isin(_EMPTY_VALUES)

        # Parse each scalar separately to handle mixed timestamp formats across pandas versions.
        dates = data["validated_at"].map(
            lambda value: pd.to_datetime(value, errors="coerce", utc=True)
            if isinstance(value, (str, pd.Timestamp)) or hasattr(value, "tzinfo")
            else pd.NaT
        )
        dates = pd.to_datetime(dates, errors="coerce", utc=True)
        valid &= dates.notna() & dates.le(pd.Timestamp.now(tz="UTC"))
        data = data.loc[valid].copy()
        if data.empty:
            raise ValueError("No independently verified training samples.")

        # AIOPS_V6_STEP56: reject conflicts before deduplication and sample counts.
        data["_v6_incident_key"] = data["incident_id"].astype(str).str.strip()
        data["_v6_validated_at"] = dates.loc[valid].to_numpy()
        counts = data.groupby("_v6_incident_key")["validated_action"].transform("nunique")
        data = data.loc[counts.eq(1)].copy()
        data = data.sort_values("_v6_validated_at", ascending=False, kind="mergesort")
        data = data.drop_duplicates("_v6_incident_key", keep="first")
        data = data.drop(columns=["_v6_incident_key", "_v6_validated_at"]).reset_index(drop=True)

        total_rows_used = len(data)
        if total_rows_used == 0:
            raise ValueError("No consistent independently verified incidents.")
        if total_rows_used < self.min_validated_samples:
            raise ValueError(
                f"Not enough validated samples. Found {total_rows_used}, "
                f"required {self.min_validated_samples}."
            )
        class_distribution = {
            str(key): int(value)
            for key, value in data["validated_action"].value_counts().to_dict().items()
        }
        weak_classes = [
            name for name, count in class_distribution.items()
            if count < self.min_samples_per_class
        ]
        if weak_classes:
            raise ValueError(
                f"Some classes have fewer than {self.min_samples_per_class} samples: {weak_classes}"
            )

        X = prepare_features(data)
        y_labels = data["validated_action"].copy()
        label_encoder = LabelEncoder()
        y_encoded = label_encoder.fit_transform(y_labels)
        return PreparedDataset(
            X=X[ALL_FEATURES].copy(),
            y_encoded=y_encoded.tolist(),
            y_labels=y_labels,
            label_encoder=label_encoder,
            class_distribution=class_distribution,
            classes=[str(name) for name in label_encoder.classes_],
            total_rows_loaded=total_rows_loaded,
            total_rows_used=total_rows_used,
            feature_count=len(ALL_FEATURES),
        )
