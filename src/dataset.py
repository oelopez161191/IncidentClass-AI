import unicodedata
from pathlib import Path

import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold, train_test_split

from src.classifier import validate_description
from src.settings import CATEGORIES


def read_dataset(path: Path) -> tuple[pd.DataFrame, int]:
    data = pd.read_csv(path, dtype=str, keep_default_na=False)
    required = ["descripcion", "categoria"]
    if not set(required).issubset(data.columns):
        raise ValueError("El CSV requiere las columnas descripcion y categoria.")
    data = data[required + (["grupo"] if "grupo" in data.columns else [])].copy()
    original_size = len(data)
    for column in data:
        data[column] = data[column].str.strip()
    if set(data["categoria"]) != set(CATEGORIES):
        raise ValueError("El dataset debe contener las cinco categorías válidas y solo esas categorías.")
    for row, description in enumerate(data["descripcion"], start=2):
        try:
            validate_description(description)
        except ValueError as exc:
            raise ValueError(f"Fila {row}: {exc}") from exc
    if "grupo" in data and data["grupo"].eq("").any():
        raise ValueError("El campo grupo debe estar completo cuando se incluye.")
    data["normalizada"] = data["descripcion"].map(
        lambda value: " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    )
    duplicates = data.groupby("normalizada", sort=False)
    if duplicates["categoria"].nunique().gt(1).any():
        raise ValueError("Hay descripciones duplicadas con categorías contradictorias.")
    if "grupo" in data and duplicates["grupo"].nunique().gt(1).any():
        raise ValueError("Hay descripciones duplicadas asignadas a distintos grupos.")
    return data.drop_duplicates("normalizada").drop(columns="normalizada").reset_index(drop=True), original_size


def split_dataset(data: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    if "grupo" not in data:
        return tuple(train_test_split(data, test_size=0.2, random_state=seed, stratify=data["categoria"]))
    if data.groupby("categoria")["grupo"].nunique().lt(5).any():
        raise ValueError("La separación por grupos requiere al menos cinco grupos por categoría.")
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
    for train_index, test_index in splitter.split(data, data["categoria"], data["grupo"]):
        train, test = data.iloc[train_index], data.iloc[test_index]
        if set(train["categoria"]) == set(test["categoria"]) == set(CATEGORIES):
            return train, test
    raise ValueError("Ninguna partición por grupos contiene las cinco categorías en ambos conjuntos.")
