"""Prétraitement v5 repris des cellules 3 et 4 du notebook Extra Trees.

Ordre des features et traitement de error_code identiques à l'entraînement.
"""
import pandas as pd

# =============================================================================
# 2. VARIABLES DU MODÈLE
# =============================================================================
CATEGORICAL_FEATURES = [
    "source",
    "service_name",
    "anomaly_type",
    "severity",
    "error_code",
]

BASE_NUMERICAL_FEATURES = [
    "cpu_usage_percent",
    "memory_usage_percent",
    "disk_usage_percent",
    "network_in_kb",
    "network_out_kb",
    "anomaly_duration_sec",
]

ENGINEERED_NUMERICAL_FEATURES = [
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

NUMERICAL_FEATURES = BASE_NUMERICAL_FEATURES + ENGINEERED_NUMERICAL_FEATURES
ALL_FEATURES = CATEGORICAL_FEATURES + NUMERICAL_FEATURES


# =============================================================================
# 3. FEATURE ENGINEERING
# =============================================================================

def normalize_input_values(dataframe):
    """
    Normalise toutes les variables utilisées par le modèle.

    Important :
    - error_code est maintenant une vraie information métier
      (500, 503, DB_TIMEOUT, OOM, DISK_FULL, etc.).
    - error_family n'est pas utilisée comme feature ML.
    - aucune information provenant de action_type n'est utilisée.
    """
    dataframe = dataframe.copy()

    # -------------------------------------------------------------------------
    # ERROR CODE
    # -------------------------------------------------------------------------
    # Normalisation spécifique afin de conserver une représentation stable
    # entre entraînement et prédiction réelle.
    if "error_code" in dataframe.columns:
        dataframe["error_code"] = (
            dataframe["error_code"]
            .fillna("UNKNOWN_ERROR")
            .astype(str)
            .str.strip()
            .str.upper()
        )

        # Cas possible si PostgreSQL / CSV transforme par exemple 500 en 500.0
        dataframe["error_code"] = dataframe["error_code"].str.replace(
            r"^(\d+)\.0$",
            r"\1",
            regex=True,
        )

        dataframe.loc[
            dataframe["error_code"].isin(["", "NAN", "NONE", "NULL"]),
            "error_code"
        ] = "UNKNOWN_ERROR"

    # -------------------------------------------------------------------------
    # AUTRES VARIABLES CATÉGORIELLES
    # -------------------------------------------------------------------------
    for column in CATEGORICAL_FEATURES:

        # error_code a déjà son traitement spécifique
        if column == "error_code":
            continue

        dataframe[column] = (
            dataframe[column]
            .fillna("UNKNOWN")
            .astype(str)
            .str.strip()
            .str.upper()
        )

        dataframe.loc[
            dataframe[column].isin(["", "NAN", "NONE", "NULL"]),
            column
        ] = "UNKNOWN"

    # -------------------------------------------------------------------------
    # VARIABLES NUMÉRIQUES
    # -------------------------------------------------------------------------
    for column in BASE_NUMERICAL_FEATURES:
        dataframe[column] = pd.to_numeric(
            dataframe[column],
            errors="coerce",
        ).fillna(0.0)

    return dataframe


def add_engineered_features(dataframe):
    """
    Feature engineering strictement ligne par ligne.

    Aucun calcul n'utilise des statistiques globales du dataset.
    Les données de validation et de test n'influencent donc pas
    la création de ces variables.
    """

    dataframe = normalize_input_values(dataframe)

    # =========================================================================
    # RÉSEAU
    # =========================================================================

    dataframe["network_total_kb"] = (
        dataframe["network_in_kb"]
        + dataframe["network_out_kb"]
    )

    dataframe["network_out_ratio"] = (
        dataframe["network_out_kb"]
        / (dataframe["network_in_kb"] + 1.0)
    )

    # =========================================================================
    # PRESSION SUR LES RESSOURCES
    # =========================================================================

    dataframe["resource_pressure"] = (
        dataframe["cpu_usage_percent"]
        + dataframe["memory_usage_percent"]
        + dataframe["disk_usage_percent"]
    ) / 3.0

    # =========================================================================
    # SÉVÉRITÉ
    # =========================================================================

    dataframe["severity_score"] = dataframe["severity"].map({
        "LOW": 1,
        "MEDIUM": 2,
        "HIGH": 3,
        "CRITICAL": 4,
    }).fillna(0)

    # =========================================================================
    # SEUILS CPU / RAM / DISQUE
    # =========================================================================

    dataframe["cpu_critical"] = (
        dataframe["cpu_usage_percent"] >= 85
    ).astype(int)

    dataframe["memory_critical"] = (
        dataframe["memory_usage_percent"] >= 85
    ).astype(int)

    dataframe["disk_critical"] = (
        dataframe["disk_usage_percent"] >= 85
    ).astype(int)

    # =========================================================================
    # RÉSEAU
    # =========================================================================

    dataframe["network_over_20mb"] = (
        dataframe["network_total_kb"] >= 20000
    ).astype(int)

    dataframe["outbound_ratio_high"] = (
        dataframe["network_out_ratio"] >= 5
    ).astype(int)

    dataframe["outbound_ratio_critical"] = (
        dataframe["network_out_ratio"] >= 10
    ).astype(int)

    # =========================================================================
    # DURÉE DE L'ANOMALIE
    # =========================================================================

    dataframe["very_short_duration"] = (
        dataframe["anomaly_duration_sec"] < 30
    ).astype(int)

    dataframe["short_duration"] = (
        dataframe["anomaly_duration_sec"] < 120
    ).astype(int)

    dataframe["long_duration"] = (
        dataframe["anomaly_duration_sec"] >= 300
    ).astype(int)

    # =========================================================================
    # INDICATEURS DE SÉVÉRITÉ
    # =========================================================================

    dataframe["critical_severity"] = (
        dataframe["severity"] == "CRITICAL"
    ).astype(int)

    dataframe["high_or_critical_severity"] = (
        dataframe["severity"].isin([
            "HIGH",
            "CRITICAL",
        ])
    ).astype(int)

    # =========================================================================
    # CARACTÉRISTIQUES DÉRIVÉES DES RESSOURCES
    # =========================================================================

    resources = [
        "cpu_usage_percent",
        "memory_usage_percent",
        "disk_usage_percent",
    ]

    dataframe["max_resource_usage"] = (
        dataframe[resources].max(axis=1)
    )

    dataframe["min_resource_usage"] = (
        dataframe[resources].min(axis=1)
    )

    dataframe["resource_usage_range"] = (
        dataframe["max_resource_usage"]
        - dataframe["min_resource_usage"]
    )

    dataframe["cpu_memory_gap"] = (
        dataframe["cpu_usage_percent"]
        - dataframe["memory_usage_percent"]
    )

    dataframe["cpu_disk_gap"] = (
        dataframe["cpu_usage_percent"]
        - dataframe["disk_usage_percent"]
    )

    dataframe["memory_disk_gap"] = (
        dataframe["memory_usage_percent"]
        - dataframe["disk_usage_percent"]
    )

    return dataframe

def prepare_features(dataframe: pd.DataFrame) -> pd.DataFrame:
    expected = CATEGORICAL_FEATURES + BASE_NUMERICAL_FEATURES
    missing = [name for name in expected if name not in dataframe.columns]
    if missing:
        raise ValueError(f"Missing required features for Extra Trees v5: {missing}")
    prepared = add_engineered_features(dataframe)
    return prepared[ALL_FEATURES].copy()
