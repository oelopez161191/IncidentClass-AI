import pandas as pd
import pytest

from src.dataset import read_dataset, split_dataset
from src.settings import CATEGORIES, DATASET


def test_dataset_and_group_split():
    data, original_size = read_dataset(DATASET)
    assert list(data.columns) == ["descripcion", "categoria", "grupo"]
    assert len(data) == original_size == 500
    assert data["categoria"].value_counts().to_dict() == dict.fromkeys(CATEGORIES, 100)
    assert data["grupo"].nunique() == 100
    train, test = split_dataset(data, seed=42)
    assert len(train) + len(test) == 500
    assert not (set(train["descripcion"]) & set(test["descripcion"]))
    assert not (set(train["grupo"]) & set(test["grupo"]))
    assert set(train["categoria"]) == set(test["categoria"]) == set(CATEGORIES)
    assert list(split_dataset(data, seed=42)[1].index) == list(test.index)


def test_duplicate_normalization_and_label_conflicts(tmp_path):
    data, _ = read_dataset(DATASET)
    sample = data.iloc[[0]].copy()
    sample["descripcion"] = "  " + sample["descripcion"].str.upper().str.replace(" ", "  ") + "  "
    filename = tmp_path / "test.csv"
    pd.concat([data, sample]).to_csv(filename, index=False)
    result, original_size = read_dataset(filename)
    assert len(result) == 500 and original_size == 501
    sample["categoria"] = CATEGORIES[1]
    pd.concat([data, sample]).to_csv(filename, index=False)
    with pytest.raises(ValueError, match="contradictorias"):
        read_dataset(filename)


def test_manual_cases_are_disjoint():
    training_examples, _ = read_dataset(DATASET)
    cases = pd.read_csv(DATASET.with_name("manual_test_cases.csv"))
    assert len(cases) >= 15
    assert set(cases["tipo"]) == {"claro", "ambiguo", "fuera_de_dominio"}
    assert not set(cases["descripcion"].str.casefold()).intersection(
        training_examples["descripcion"].str.casefold()
    )
