import argparse
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from src.dataset import read_dataset, split_dataset
from src.evaluation import sha256, write_reports
from src.settings import DATASET, MODEL, REPORTS

TFIDF_PARAMS = {
    "lowercase": True,
    "strip_accents": "unicode",
    "ngram_range": (1, 2),
    "sublinear_tf": True,
}


def build_pipeline(seed: int) -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(**TFIDF_PARAMS)),
        ("classifier", LogisticRegression(max_iter=1000, random_state=seed)),
    ])


def train(dataset: Path, model_path: Path, reports: Path, seed: int = 42) -> dict:
    data, original_size = read_dataset(dataset)
    training, test = split_dataset(data, seed)
    pipeline = build_pipeline(seed)
    pipeline.fit(training["descripcion"], training["categoria"])

    model_path.parent.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(dir=model_path.parent) as staged_model_dir,
        TemporaryDirectory(dir=reports) as staged_reports_dir,
    ):
        staged_model = Path(staged_model_dir) / model_path.name
        staged_reports = Path(staged_reports_dir)
        joblib.dump(pipeline, staged_model)
        metadata = {
            "seed": seed,
            "data_source": "sintético" if dataset.resolve() == DATASET.resolve() else "CSV proporcionado por CLI",
            "dataset_sha256": sha256(dataset),
            "model_sha256": sha256(staged_model),
            "original_size": original_size,
            "clean_size": len(data),
            "train_size": len(training),
            "test_size": len(test),
            "split": "StratifiedGroupKFold" if "grupo" in data else "estratificada",
            "distribution": data["categoria"].value_counts().to_dict(),
            "train_distribution": training["categoria"].value_counts().to_dict(),
            "test_distribution": test["categoria"].value_counts().to_dict(),
            "tfidf": TFIDF_PARAMS,
            "logistic_regression": pipeline["classifier"].get_params(),
        }
        metrics = write_reports(staged_reports, pipeline, test, metadata)
        os.replace(staged_model, model_path)
        for report in ("classification_report.txt", "confusion_matrix.png", "test_predictions.csv", "metrics.json"):
            os.replace(staged_reports / report, reports / report)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Entrena y evalúa el clasificador de incidentes.")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--reports", type=Path, default=REPORTS)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        metrics = train(args.dataset, args.model, args.reports, args.seed)
    except (ValueError, OSError) as exc:
        print(f"Entrenamiento fallido: {exc}", file=sys.stderr)
        return 1
    print(f"Entrenamiento: {metrics['train_size']}. Prueba: {metrics['test_size']}.")
    print(f"Exactitud: {metrics['accuracy']:.2%}. F1 macro: {metrics['macro_f1']:.4f}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
