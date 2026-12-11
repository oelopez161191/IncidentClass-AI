import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import matplotlib
import pandas as pd
import sklearn
from sklearn.metrics import ConfusionMatrixDisplay, accuracy_score, classification_report, confusion_matrix

from src.settings import CATEGORIES

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_reports(destination, model, test, metadata):
    actual = test["categoria"]
    descriptions = test["descripcion"]
    predicted = model.predict(descriptions)
    probabilities = model.predict_proba(descriptions).max(axis=1)
    matrix = confusion_matrix(actual, predicted, labels=CATEGORIES)
    report = classification_report(
        actual, predicted, labels=CATEGORIES, zero_division=0, output_dict=True
    )
    metrics = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "python_version": sys.version.split()[0],
        "scikit_learn_version": sklearn.__version__,
        "accuracy": accuracy_score(actual, predicted),
        "macro_f1": report["macro avg"]["f1-score"],
        "classification_report": report,
        "labels": list(CATEGORIES),
        "confusion_matrix": matrix.tolist(),
        "limitation": "Los resultados con datos sintéticos no acreditan rendimiento en incidentes reales.",
        **metadata,
    }
    pd.DataFrame({
        "descripcion": descriptions.to_numpy(),
        "categoria_real": actual.to_numpy(),
        "categoria_predicha": predicted,
        "probabilidad_maxima": probabilities,
        "acierto": actual.to_numpy() == predicted,
    }).to_csv(destination / "test_predictions.csv", index=False, encoding="utf-8")
    (destination / "classification_report.txt").write_text(
        classification_report(actual, predicted, labels=CATEGORIES, zero_division=0)
        + "\n" + metrics["limitation"] + "\n",
        encoding="utf-8",
    )
    figure, axis = plt.subplots(figsize=(8, 6), layout="constrained")
    try:
        ConfusionMatrixDisplay(matrix, display_labels=CATEGORIES).plot(
            ax=axis, cmap="Blues", colorbar=False, xticks_rotation=25
        )
        axis.set(xlabel="Categoría predicha", ylabel="Categoría real")
        figure.savefig(destination / "confusion_matrix.png", dpi=150)
    finally:
        plt.close(figure)
    (destination / "metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return metrics
