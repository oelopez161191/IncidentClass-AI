from dataclasses import dataclass
from math import fsum, isclose

import numpy as np
from scipy.sparse import issparse

from src.classifier import validate_description
from src.severity import severity_input


@dataclass(frozen=True)
class Contribution:
    label: str
    source: str
    value: float
    margin: float


@dataclass(frozen=True)
class Decision:
    winner: str | int
    runner_up: str | int
    margin: float
    intercept: float
    contributions: tuple[Contribution, ...]
    scores: tuple[tuple[str | int, float, float], ...]


def _explain(pipeline, inputs) -> Decision:
    preprocessing = pipeline[:-1]
    classifier = pipeline.named_steps["classifier"]
    transformed = preprocessing.transform(inputs)
    probabilities = classifier.predict_proba(transformed)[0]
    scores = classifier.decision_function(transformed)[0]
    classes = classifier.classes_.tolist()
    if len(classes) < 3 or classifier.coef_.shape[0] != len(classes):
        raise ValueError("Se requiere un modelo lineal multiclase compatible.")
    order = np.argsort(-probabilities, kind="stable")
    winner, runner_up = order[:2]
    weights = classifier.coef_[winner] - classifier.coef_[runner_up]
    intercept = float(classifier.intercept_[winner] - classifier.intercept_[runner_up])
    values = transformed.toarray().ravel() if issparse(transformed) else np.asarray(transformed).ravel()
    names = preprocessing.get_feature_names_out()
    contributions = []
    for index in np.flatnonzero(values):
        name = names[index]
        source = "Categoría" if name.startswith("categoria__categoria_") else "Texto"
        label = name.removeprefix("categoria__categoria_") if source == "Categoría" else name.removeprefix("texto__")
        contributions.append(Contribution(
            label, source, float(values[index]), float(values[index] * weights[index])
        ))
    margin = float(scores[winner] - scores[runner_up])
    if not isclose(intercept + fsum(item.margin for item in contributions), margin, abs_tol=1e-9):
        raise ValueError("La suma de aportes no coincide con los puntajes del modelo.")
    return Decision(
        classes[winner], classes[runner_up], margin, intercept, tuple(contributions),
        tuple((classes[i], float(probabilities[i]), float(scores[i])) for i in order),
    )


def explain_category(model, description: str) -> Decision:
    return _explain(model, [validate_description(description)])


def explain_severity(model, description: str, category: str) -> Decision:
    return _explain(model, severity_input(description, category))
