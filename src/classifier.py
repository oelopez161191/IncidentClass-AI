import math
from pathlib import Path
from typing import Protocol

import joblib

from src.settings import CATEGORIES, MODEL

MIN_LENGTH = 10
MAX_LENGTH = 3000
REVIEW_THRESHOLD = 0.60


class ProbabilisticModel(Protocol):
    @property
    def classes_(self): ...

    def predict_proba(self, texts: list[str]): ...


def load_model(path: Path = MODEL) -> ProbabilisticModel:
    """Load only a trusted artifact produced by the local training command."""
    if path.is_symlink():
        raise ValueError("El archivo del modelo debe ser un artefacto local del proyecto.")
    if not path.is_file():
        raise FileNotFoundError("Modelo no disponible. Ejecuta python -m src.train.")
    return joblib.load(path)


def validate_description(text: str, min_length: int = MIN_LENGTH) -> str:
    if not isinstance(text, str):
        raise ValueError("La descripción debe ser texto.")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"La descripción admite hasta {MAX_LENGTH} caracteres.")
    text = text.strip()
    if len(text) < min_length or not any(char.isalnum() for char in text):
        raise ValueError(f"Escribe una descripción de al menos {min_length} caracteres.")
    return text


def classify_incident(
    model: ProbabilisticModel, description: str, threshold: float = REVIEW_THRESHOLD
) -> dict:
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ValueError("El umbral debe estar entre 0 y 1.")
    text = validate_description(description)
    categories = list(model.classes_)
    scores = [float(value) for value in model.predict_proba([text])[0]]
    if (
        len(categories) != len(CATEGORIES)
        or set(categories) != set(CATEGORIES)
        or len(scores) != len(categories)
        or any(not 0 <= score <= 1 for score in scores)
        or not math.isclose(sum(scores), 1.0, abs_tol=1e-7)
    ):
        raise RuntimeError("La salida del modelo no es válida. Regenera el modelo local.")
    probabilities = sorted(zip(categories, scores, strict=True), key=lambda row: -row[1])
    category, confidence = probabilities[0]
    return {
        "category": str(category),
        "confidence": confidence,
        "requires_review": confidence < threshold,
        "probabilities": [
            {"category": str(label), "probability": score} for label, score in probabilities
        ],
    }
