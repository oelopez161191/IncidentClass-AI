import json
import math
from types import SimpleNamespace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import src.classifier
import src.severity
import src.settings
import src.streamlit_severity
from src.classifier import classify_incident, load_model
from src.evaluation import sha256
from src.settings import CATEGORIES, DATASET, ROOT
from src.train import train
from src.train_severity import SEVERITY_DATASET, train_severity


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    root = tmp_path_factory.mktemp("training")
    model = root / "models" / "test.joblib"
    reports = root / "reports"
    metrics = train(DATASET, model, reports)
    return model, reports, metrics


def test_training_reports_are_coherent(trained):
    model, reports, metrics = trained
    saved = json.loads((reports / "metrics.json").read_text(encoding="utf-8"))
    row_predictions = pd.read_csv(reports / "test_predictions.csv")
    assert len(row_predictions) == metrics["test_size"]
    assert row_predictions["acierto"].mean() == pytest.approx(metrics["accuracy"])
    assert sum(map(sum, saved["confusion_matrix"])) == metrics["test_size"]
    assert saved["model_sha256"] == sha256(model)
    assert saved["dataset_sha256"] == sha256(DATASET)
    assert (reports / "classification_report.txt").stat().st_size > 0
    assert (reports / "confusion_matrix.png").read_bytes().startswith(b"\x89PNG")
    prediction = classify_incident(load_model(model), row_predictions.iloc[0]["descripcion"])
    assert prediction["category"] in CATEGORIES
    assert all(math.isfinite(row["probability"]) for row in prediction["probabilities"])


def test_streamlit_flow(trained, monkeypatch):
    model, reports, _ = trained
    monkeypatch.setattr(src.settings, "MODEL", model)
    monkeypatch.setattr(src.settings, "REPORTS", reports)
    monkeypatch.setattr(src.classifier, "load_model", lambda: load_model(model))
    severity_model = SimpleNamespace(classes_=[1, 2, 3, 4], predict_proba=lambda _: [[0.85, 0.05, 0.05, 0.05]])
    monkeypatch.setattr(src.streamlit_severity, "severity_model_for_app", lambda: severity_model)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Clasificador", "Modelo de IA", "Evaluación"]
    assert any(metric.label == "F1 macro" for metric in app.metric)
    app.button[-1].click().run()
    assert any("al menos" in item.value for item in app.warning)
    app.text_area[0].set_value("El cliente VPN se queda negociando en el portátil")
    app.button[-1].click().run()
    assert not app.exception
    assert any(metric.label == "Categoría sugerida" for metric in app.metric)
    assert any(metric.label == "Probabilidad estimada" for metric in app.metric)
    assert any(":red-badge[🔴 Crítica]" in item.value for item in app.markdown)
    app.selectbox[0].select_index(0).run()
    app.button[0].click().run()
    assert "Wi-Fi" in app.text_area[0].value
    app.button[1].click().run()
    assert app.text_area[0].value == ""


def test_streamlit_missing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(src.settings, "MODEL", tmp_path / "missing.joblib")
    monkeypatch.setattr(src.settings, "REPORTS", tmp_path)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert any("Modelo no disponible" in item.value for item in app.warning)
    assert any("reporte disponible" in item.value for item in app.info)


def test_streamlit_displays_severity_evaluation_for_current_models(trained, tmp_path, monkeypatch):
    category_model, _, _ = trained
    severity_model = tmp_path / "severity.joblib"
    report = train_severity(SEVERITY_DATASET, category_model, severity_model, tmp_path, seed=42)
    monkeypatch.setattr(src.settings, "MODEL", category_model)
    monkeypatch.setattr(src.settings, "REPORTS", tmp_path)
    monkeypatch.setattr(src.severity, "SEVERITY_MODEL", severity_model)

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert any("120 casos para entrenamiento" in caption.value for caption in app.caption)
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["Exactitud de gravedad"] == f"{report['with_predicted_category']['accuracy']:.1%}"
    assert metrics["Casos evaluados"] == "40"
    assert list(app.dataframe[-1].value.index) == ["Crítica", "Alta", "Media", "Baja"]

    report["category_model_sha256"] = "otro-modelo"
    (tmp_path / "severity_metrics.json").write_text(json.dumps(report), encoding="utf-8")
    app.run()
    assert not app.exception
    assert all(metric.label != "Exactitud de gravedad" for metric in app.metric)
    assert any("No hay un reporte de gravedad" in item.value for item in app.info)
