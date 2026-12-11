import argparse
import hashlib
import json
import os
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from src.classifier import load_model, validate_description
from src.settings import CATEGORIES, MODEL, REPORTS, ROOT
from src.severity import SEVERITY_LEVELS, SEVERITY_MODEL

SEVERITY_DATASET = ROOT / "data" / "severity.csv"
FEATURES = ["descripcion", "categoria"]


def read_severity_data(path: Path) -> pd.DataFrame:
    data = pd.read_csv(
        path, keep_default_na=False, dtype={"descripcion": str, "categoria": str, "grupo": str}
    )
    if not set([*FEATURES, "gravedad", "grupo"]).issubset(data.columns):
        raise ValueError("El CSV requiere descripcion, categoria, gravedad y grupo.")
    if set(data["categoria"]) != set(CATEGORIES) or set(data["gravedad"]) != set(SEVERITY_LEVELS):
        raise ValueError("Se requieren las cinco categorías y los cuatro niveles de gravedad.")
    data["descripcion"] = data["descripcion"].map(validate_description)
    normalized = data["descripcion"].map(
        lambda value: " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    )
    data["grupo"] = data["grupo"].str.strip()
    if normalized.duplicated().any() or data["grupo"].eq("").any():
        raise ValueError("Hay descripciones duplicadas o grupos vacíos.")
    for _, group in data.groupby("grupo"):
        if group["categoria"].nunique() != 1 or set(group["gravedad"]) != set(SEVERITY_LEVELS):
            raise ValueError("Cada grupo debe pertenecer a una categoría e incluir los cuatro niveles.")
    return data


def split_severity_data(data: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    training, reserved = [], []
    for category, group in data.groupby("categoria"):
        if group["grupo"].nunique() < 4:
            raise ValueError(f"Se requieren al menos cuatro grupos para {category}.")
        splitter = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed)
        train_index, test_index = next(splitter.split(group, groups=group["grupo"]))
        training.append(group.iloc[train_index])
        reserved.append(group.iloc[test_index])
    return pd.concat(training), pd.concat(reserved)


def build_severity_pipeline(seed: int) -> Pipeline:
    features = ColumnTransformer(
        [
            ("texto", TfidfVectorizer(strip_accents="unicode", ngram_range=(1, 2), sublinear_tf=True), "descripcion"),
            ("categoria", OneHotEncoder(handle_unknown="ignore"), ["categoria"]),
        ],
        transformer_weights={"categoria": 0.35},
    )
    return Pipeline([
        ("features", features),
        ("classifier", LogisticRegression(C=6, max_iter=1000, random_state=seed)),
    ])


def evaluate(model: Pipeline, features: pd.DataFrame, actual: pd.Series) -> tuple[dict, object]:
    predictions = model.predict(features)
    report = classification_report(
        actual, predictions, labels=SEVERITY_LEVELS, output_dict=True, zero_division=0
    )
    return {
        "accuracy": accuracy_score(actual, predictions),
        "macro_f1": report["macro avg"]["f1-score"],
        "confusion_matrix": confusion_matrix(actual, predictions, labels=SEVERITY_LEVELS).tolist(),
        "by_level": report,
    }, predictions


def train_severity(dataset: Path, category_model: Path, model_path: Path, reports: Path, seed: int) -> dict:
    data = read_severity_data(dataset)
    training, test = split_severity_data(data, seed)
    category_classifier = load_model(category_model)
    severity = build_severity_pipeline(seed).fit(training[FEATURES], training["gravedad"])
    reference_metrics, _ = evaluate(severity, test[FEATURES], test["gravedad"])
    predicted_categories = category_classifier.predict(test["descripcion"])
    inferred_features = test[FEATURES].assign(categoria=predicted_categories)
    metrics, predicted_levels = evaluate(severity, inferred_features, test["gravedad"])
    model_path.parent.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=model_path.parent) as temporary:
        staged = Path(temporary) / model_path.name
        joblib.dump(severity, staged)
        result = {
            "generated_at": datetime.now(UTC).isoformat(),
            "seed": seed,
            "scikit_learn_version": sklearn.__version__,
            "features": FEATURES,
            "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
            "severity_model_sha256": hashlib.sha256(staged.read_bytes()).hexdigest(),
            "category_model_sha256": hashlib.sha256(category_model.read_bytes()).hexdigest(),
            "train_size": len(training),
            "test_size": len(test),
            "train_groups": sorted(training["grupo"].unique()),
            "test_groups": sorted(test["grupo"].unique()),
            "levels": SEVERITY_LEVELS,
            "accuracy_of_supplied_categories": accuracy_score(test["categoria"], predicted_categories),
            "with_predicted_category": metrics,
            "with_reference_category": reference_metrics,
        }
        os.replace(staged, model_path)
    test.assign(
        categoria_predicha=predicted_categories,
        gravedad_predicha=predicted_levels,
        probabilidad=severity.predict_proba(inferred_features).max(axis=1),
    ).to_csv(reports / "severity_predictions.csv", index=False)
    (reports / "severity_metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Entrena y verifica el modelo de gravedad de incidentes.")
    parser.add_argument("--dataset", type=Path, default=SEVERITY_DATASET)
    parser.add_argument("--category-model", type=Path, default=MODEL)
    parser.add_argument("--model", type=Path, default=SEVERITY_MODEL)
    parser.add_argument("--reports", type=Path, default=REPORTS)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        metrics = train_severity(args.dataset, args.category_model, args.model, args.reports, args.seed)
    except (ValueError, OSError) as error:
        print(f"No se pudo entrenar el modelo de gravedad: {error}", file=sys.stderr)
        return 1
    measured = metrics["with_predicted_category"]
    print(f"Entrenamiento: {metrics['train_size']}. Evaluación: {metrics['test_size']}.")
    print(f"Exactitud con categoría inferida: {measured['accuracy']:.2%}. F1 macro: {measured['macro_f1']:.4f}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
