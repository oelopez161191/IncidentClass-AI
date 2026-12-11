import pandas as pd
import pytest

from src.severity import SEVERITY_LEVELS, classify_severity
from src.ticket_auth import Principal, REQUESTER
from src.tickets import TicketService
from src.train_severity import (
    FEATURES,
    SEVERITY_DATASET,
    build_severity_pipeline,
    read_severity_data,
    split_severity_data,
)
from src.settings import CATEGORIES


def test_severity_data_reserves_groups_in_every_category():
    dataset = read_severity_data(SEVERITY_DATASET)
    assert dataset.groupby(["categoria", "gravedad"]).size().eq(8).all()
    training, test = split_severity_data(dataset, 42)
    assert (len(training), len(test)) == (120, 40)
    assert set(training["grupo"]).isdisjoint(test["grupo"])
    assert set(test["categoria"]) == set(CATEGORIES)
    assert set(test["gravedad"]) == set(SEVERITY_LEVELS)


def test_trained_pipeline_supplies_a_valid_suggestion():
    dataset = read_severity_data(SEVERITY_DATASET)
    training, test = split_severity_data(dataset, 42)
    model = build_severity_pipeline(42).fit(training[FEATURES], training["gravedad"])
    sample = test.iloc[0]
    result = classify_severity(model, sample["descripcion"], sample["categoria"])
    assert result.level in SEVERITY_LEVELS
    assert 0 < result.probability <= 1
    with pytest.raises(ValueError, match="categoría"):
        classify_severity(model, sample["descripcion"], "No registrada")


def test_ticket_uses_inferred_category_and_keeps_confirmed_priority():
    class CategoryModel:
        classes_ = CATEGORIES

        def predict_proba(self, descriptions):
            assert descriptions == ["El sistema de cobros de la sucursal no responde."]
            return [[0.02, 0.92, 0.02, 0.02, 0.02]]

    class SeverityModel:
        classes_ = SEVERITY_LEVELS

        def predict_proba(self, frame):
            pd.testing.assert_frame_equal(
                frame,
                pd.DataFrame({
                    "descripcion": ["El sistema de cobros de la sucursal no responde."],
                    "categoria": ["Software"],
                }),
            )
            return [[0.40, 0.30, 0.20, 0.10]]

    class Repository:
        def add(self, incident, owner_id):
            assert owner_id == 3
            assert incident.priority == 2
            assert incident.severity.level == 1
            return 99, "Software"

    service = TicketService(Repository())
    actor = Principal(3, "usuario@empresa.com", REQUESTER)
    analysis = service.analyze(
        actor, CategoryModel(), "El sistema de cobros de la sucursal no responde.", SeverityModel()
    )
    assert analysis.severity.requires_review
    ticket_id, draft = service.create_from_analysis(actor, analysis, priority=2)
    assert (ticket_id, draft.suggested_category, draft.priority) == (99, "Software", 2)
