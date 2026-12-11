import math
from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd

from src.classifier import validate_description
from src.settings import CATEGORIES, ROOT

SEVERITY_MODEL = ROOT / "models" / "severity_classifier.joblib"
SEVERITY_LEVELS = (1, 2, 3, 4)
SEVERITY_REVIEW_THRESHOLD = 0.55


@dataclass(frozen=True)
class SeverityPrediction:
    level: int
    probability: float
    requires_review: bool


def load_severity_model(path: Path = SEVERITY_MODEL):
    if path.is_symlink():
        raise ValueError("El modelo de gravedad debe ser un artefacto local del proyecto.")
    if not path.is_file():
        raise FileNotFoundError("Entrena el modelo de gravedad con python -m src.train_severity.")
    return joblib.load(path)


def severity_input(description: str, category: str) -> pd.DataFrame:
    text = validate_description(description)
    if category not in CATEGORIES:
        raise ValueError("La categoría no es válida para el modelo de gravedad.")
    return pd.DataFrame({"descripcion": [text], "categoria": [category]})


def classify_severity(model, description: str, category: str) -> SeverityPrediction:
    frame = severity_input(description, category)
    levels = list(model.classes_)
    scores = [float(probability) for probability in model.predict_proba(frame)[0]]
    if (
        len(levels) != len(SEVERITY_LEVELS)
        or set(levels) != set(SEVERITY_LEVELS)
        or len(scores) != len(levels)
        or any(not 0 <= probability <= 1 for probability in scores)
        or not math.isclose(sum(scores), 1.0, abs_tol=1e-7)
    ):
        raise RuntimeError("La salida del modelo de gravedad no es válida.")
    level, score = max(zip(levels, scores, strict=True), key=lambda item: item[1])
    return SeverityPrediction(int(level), score, score < SEVERITY_REVIEW_THRESHOLD)
