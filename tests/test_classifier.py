import pytest

from src.classifier import MAX_LENGTH, classify_incident, load_model, validate_description
from src.settings import CATEGORIES


class StubModel:
    classes_ = tuple(reversed(CATEGORIES))

    def predict_proba(self, texts):
        assert texts == ["Descripción de prueba"]
        return [[0.10, 0.12, 0.18, 0.54, 0.06]]


@pytest.mark.parametrize("value", ["", "  ", "corto", 42, None, "!" * 12, "a" * (MAX_LENGTH + 1)])
def test_invalid_descriptions(value):
    with pytest.raises(ValueError):
        validate_description(value)


@pytest.mark.parametrize("threshold", [-1, 1.1, float("nan"), "0.60", True])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError, match="umbral"):
        classify_incident(StubModel(), "Descripción de prueba", threshold)


def test_classification_orders_and_preserves_probabilities():
    result = classify_incident(StubModel(), " Descripción de prueba ")
    assert result["category"] == "Software"
    assert result["confidence"] == 0.54
    assert result["requires_review"]
    assert not classify_incident(StubModel(), "Descripción de prueba", 0.54)["requires_review"]
    rows = result["probabilities"]
    assert {row["category"] for row in rows} == set(CATEGORIES)
    assert [row["probability"] for row in rows] == [0.54, 0.18, 0.12, 0.10, 0.06]
    assert sum(row["probability"] for row in rows) == pytest.approx(1)


def test_missing_model(tmp_path):
    with pytest.raises(FileNotFoundError, match="python -m src.train"):
        load_model(tmp_path / "missing.joblib")
