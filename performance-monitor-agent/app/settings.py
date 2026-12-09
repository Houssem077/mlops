"""
Charge les seuils depuis le fichier YAML,
avec possibilité de surcharge via variables d'environnement.

Priorité : ENV VAR > thresholds.yml > valeur par défaut
"""
import os
import yaml
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _load_yaml() -> dict:
    path = os.getenv("THRESHOLDS_FILE", "thresholds.yml")
    try:
        with open(path, "r") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        print(f"[WARNING] Fichier seuils introuvable : {path} — valeurs par défaut utilisées.")
        return {}


@dataclass(frozen=True)
class Thresholds:
    accuracy_warning: float
    accuracy_critical: float
    latency_ms_warning: float
    latency_ms_critical: float
    business_errors_warning: int
    business_errors_critical: int


def load_thresholds() -> Thresholds:
    yml = _load_yaml()

    acc  = yml.get("accuracy", {})
    lat  = yml.get("latency_ms", {})
    be   = yml.get("business_errors", {})

    return Thresholds(
        # Les variables d'env ont la priorité sur le YAML
        accuracy_warning         = float(os.getenv("ACCURACY_WARNING",         acc.get("warning",  0.85))),
        accuracy_critical        = float(os.getenv("ACCURACY_CRITICAL",        acc.get("critical", 0.75))),
        latency_ms_warning       = float(os.getenv("LATENCY_MS_WARNING",       lat.get("warning",  300.0))),
        latency_ms_critical      = float(os.getenv("LATENCY_MS_CRITICAL",      lat.get("critical", 600.0))),
        business_errors_warning  = int(os.getenv("BUSINESS_ERRORS_WARNING",    be.get("warning",   5))),
        business_errors_critical = int(os.getenv("BUSINESS_ERRORS_CRITICAL",   be.get("critical",  15))),
    )


# Instance unique chargée au démarrage de l'application
THRESHOLDS = load_thresholds()