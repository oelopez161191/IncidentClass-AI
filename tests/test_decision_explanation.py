import math

import pytest
from streamlit.testing.v1 import AppTest

import src.classifier
import src.settings
import src.streamlit_severity
from src.classifier import classify_incident
from src.dataset import read_dataset, split_dataset
from src.decision_explanation import explain_category, explain_severity
from src.settings import DATASET, ROOT
from src.severity import classify_severity
from src.train import build_pipeline
from src.train_severity import FEATURES, SEVERITY_DATASET, build_severity_pipeline, read_severity_data, split_severity_data

DESCRIPTION = "El sistema de cobros de todas las sucursales está caído y no hay alternativa."


@pytest.fixture(scope="module")
def models():
    categories, _ = read_dataset(DATASET)
    training, _ = split_dataset(categories, 42)
    severity_training, _ = split_severity_data(read_severity_data(SEVERITY_DATASET), 42)
    return (
        build_pipeline(42).fit(training["descripcion"], training["categoria"]),
        build_severity_pipeline(42).fit(severity_training[FEATURES], severity_training["gravedad"]),
    )


def test_real_model_contributions_match_the_decision(models):
    category_model, severity_model = models
    actual = classify_incident(category_model, DESCRIPTION)
    category = explain_category(category_model, DESCRIPTION)
    severity = explain_severity(severity_model, DESCRIPTION, category.winner)
    severity_prediction = classify_severity(severity_model, DESCRIPTION, category.winner)
    assert category.winner == actual["category"]
    assert category.runner_up == actual["probabilities"][1]["category"]
    assert category.scores[0][1] == pytest.approx(actual["confidence"])
    assert severity.winner == severity_prediction.level
    assert severity.scores[0][1] == pytest.approx(severity_prediction.probability)
    encoded, = [value for value in severity.contributions if value.source == "Categoría"]
    assert encoded.label == category.winner
    assert encoded.value == pytest.approx(0.35)
    for decision in (category, severity):
        assert decision.scores[0][2] - decision.scores[1][2] == pytest.approx(decision.margin)
        assert decision.intercept + math.fsum(item.margin for item in decision.contributions) == pytest.approx(
            decision.margin
        )


def test_unseen_terms_leave_only_the_intercept_for_category(models):
    category, _ = models
    explanation = explain_category(category, "zzqzxqz zzqzxqz")
    assert not explanation.contributions
    assert explanation.margin == pytest.approx(explanation.intercept)


def test_classifier_renders_the_two_explanations(models, tmp_path, monkeypatch):
    category, severity = models
    placeholder = tmp_path / "test-model.joblib"
    placeholder.touch()
    monkeypatch.setattr(src.settings, "MODEL", placeholder)
    monkeypatch.setattr(src.classifier, "load_model", lambda: category)
    monkeypatch.setattr(src.streamlit_severity, "severity_model_for_app", lambda: severity)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    app.text_area[0].set_value(DESCRIPTION)
    app.button[-1].click().run()
    assert not app.exception
    panel, = [section for section in app.expander if section.label == "Ver decisión de la IA"]
    assert any("1. Modelo de categoría" in item.value for item in panel.markdown)
    assert any("2. Modelo de gravedad" in item.value for item in panel.markdown)
    assert any("Aporte de la categoría" in item.value for item in panel.caption)
    assert len(panel.dataframe) == 4
