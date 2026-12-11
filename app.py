import hashlib
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src.classifier import MAX_LENGTH, REVIEW_THRESHOLD, classify_incident, load_model
from src.settings import CATEGORIES, MODEL, REPORTS
from src.severity import SEVERITY_LEVELS, SEVERITY_MODEL, classify_severity
from src.streamlit_explanation import show_explanation
from src.streamlit_priority import priority_badge, priority_label
from src.streamlit_severity import severity_model_for_app
from src.tickets import PRIORITIES

TRAINING_INSTRUCTION = "Desde la carpeta del proyecto, ejecuta `python -m src.train`."
SEVERITY_TRAINING_INSTRUCTION = "Desde la carpeta del proyecto, ejecuta `python -m src.train_severity`."
EXAMPLES = (
    "Desde esta mañana mi portátil se conecta al Wi-Fi pero no navega.",
    "El programa de inventario se cierra antes de guardar los cambios.",
    "El ventilador del equipo hace un ruido nuevo y deja de girar.",
    "Aparecen sesiones iniciadas desde dispositivos que el usuario no reconoce.",
    "Una transacción quedó bloqueada al actualizar la tabla de inventario.",
)


@st.cache_resource(show_spinner=False)
def cached_model(model_revision):
    return load_model()


@st.cache_data(show_spinner=False)
def model_digest(path: Path, revision):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def model_revision(path: Path = MODEL):
    info = path.stat()
    return info.st_mtime_ns, info.st_size


def get_metrics():
    try:
        metrics = json.loads((REPORTS / "metrics.json").read_text(encoding="utf-8"))
        if metrics["schema_version"] == 1 and metrics["model_sha256"] == model_digest(MODEL, model_revision()):
            return metrics
    except (ValueError, OSError, KeyError, TypeError):
        return None
    return None


def get_severity_metrics():
    try:
        metrics = json.loads((REPORTS / "severity_metrics.json").read_text(encoding="utf-8"))
        if (
            tuple(metrics["levels"]) == SEVERITY_LEVELS
            and metrics["category_model_sha256"] == model_digest(MODEL, model_revision())
            and metrics["severity_model_sha256"] == model_digest(SEVERITY_MODEL, model_revision(SEVERITY_MODEL))
        ):
            return metrics
    except (ValueError, OSError, KeyError, TypeError):
        return None
    return None


def show_classifier():
    st.caption("Omite contraseñas, datos personales y detalles internos en la descripción.")
    example = st.selectbox("Ejemplos", EXAMPLES, index=None, placeholder="Selecciona una descripción")
    use, clear = st.columns(2)
    use.button("Usar ejemplo", disabled=example is None, on_click=set_description, args=(example,))
    clear.button("Limpiar", on_click=set_description, args=("",))
    with st.form("incident"):
        description = st.text_area("Descripción del incidente", max_chars=MAX_LENGTH, key="description")
        submitted = st.form_submit_button("Analizar incidente", type="primary")
    if not MODEL.is_file():
        st.warning(f"Modelo no disponible. {TRAINING_INSTRUCTION}")
        return
    if not submitted:
        return
    try:
        model = cached_model(model_revision())
    except Exception:
        st.error(f"No se pudo cargar el modelo local. {TRAINING_INSTRUCTION}")
        return
    try:
        result = classify_incident(model, description)
    except ValueError as exc:
        st.warning(str(exc))
        return
    except Exception:
        st.error(f"No se pudo clasificar el incidente. {TRAINING_INSTRUCTION}")
        return
    category, score = st.columns(2)
    category.metric("Categoría sugerida", result["category"])
    score.metric("Probabilidad estimada", f"{result['confidence']:.1%}")
    if result["requires_review"]:
        st.warning(f"Se requiere revisión manual. La probabilidad máxima es inferior al {REVIEW_THRESHOLD:.0%}.")
    for row in result["probabilities"]:
        st.progress(row["probability"], text=f"{row['category']} · {row['probability']:.1%}")
    severity_model = severity_model_for_app()
    if severity_model is not None:
        try:
            severity = classify_severity(severity_model, description, result["category"])
        except (ValueError, RuntimeError):
            st.info("La estimación de gravedad no está disponible.")
            severity_model = None
        else:
            st.markdown(f"**Gravedad sugerida** {priority_badge(severity.level)}")
            st.caption(f"Probabilidad estimada de gravedad: {severity.probability:.1%}.")
            if severity.requires_review:
                st.warning("Confirma el impacto del incidente antes de asignar la prioridad.")
    st.caption("La probabilidad es una estimación. El modelo puede asignar una categoría a textos fuera de su dominio.")
    show_explanation(model, severity_model, description, result["category"])


def set_description(text):
    st.session_state["description"] = text


def show_model(metrics, severity_metrics):
    st.subheader("Modelo de categorías")
    st.write(
        "El aprendizaje supervisado usa descripciones etiquetadas. TF-IDF representa términos y pares "
        "de términos. La regresión logística estima la categoría más probable."
    )
    st.write("Categorías", " · ".join(CATEGORIES))
    st.write("El entrenamiento se ejecuta por separado. La aplicación carga el modelo local para clasificar.")
    if metrics:
        st.write(
            f"Datos de origen {metrics['data_source']}. Entrenamiento con "
            f"{metrics['train_size']} descripciones y evaluación con {metrics['test_size']}."
        )
        st.bar_chart(pd.Series(metrics["distribution"], name="Incidentes"))
    st.subheader("Modelo de gravedad")
    st.write("Usa la descripción y la categoría predicha para sugerir un nivel según el impacto del incidente.")
    st.dataframe(
        pd.DataFrame(
            [(priority_label(level), priority.definition) for level, priority in PRIORITIES.items()],
            columns=["Semáforo", "Impacto"],
        ),
        hide_index=True,
        width="stretch",
    )
    if severity_metrics:
        st.caption(
            f"{severity_metrics['train_size']} casos para entrenamiento y "
            f"{severity_metrics['test_size']} casos reservados para evaluación. Los datos son sintéticos."
        )
    else:
        st.info(f"No hay datos de entrenamiento de gravedad para los modelos actuales. {SEVERITY_TRAINING_INSTRUCTION}")


def show_evaluation(metrics):
    st.subheader("Evaluación de categorías")
    if not metrics:
        st.info(f"No hay un reporte disponible para el modelo actual. {TRAINING_INSTRUCTION}")
        return
    accuracy, macro_f1 = st.columns(2)
    accuracy.metric("Exactitud", f"{metrics['accuracy']:.1%}")
    macro_f1.metric("F1 macro", f"{metrics['macro_f1']:.3f}")
    rows = [metrics["classification_report"][label] for label in CATEGORIES]
    table = pd.DataFrame(rows, index=CATEGORIES).rename(columns={
        "precision": "Precisión", "recall": "Exhaustividad", "f1-score": "F1", "support": "Casos"
    })
    st.dataframe(table.round(3), width="stretch")
    st.subheader("Matriz de confusión")
    matrix = pd.DataFrame(
        metrics["confusion_matrix"], index=metrics["labels"], columns=metrics["labels"]
    ).rename_axis(index="Categoría real", columns="Categoría predicha")
    st.dataframe(matrix, width="stretch")
    st.caption("Filas: categorías reales. Columnas: categorías predichas.")
    st.warning(metrics["limitation"])


def show_severity_evaluation(metrics):
    st.subheader("Evaluación de gravedad")
    if not metrics:
        st.info(f"No hay un reporte de gravedad para los modelos actuales. {SEVERITY_TRAINING_INSTRUCTION}")
        return
    measured = metrics["with_predicted_category"]
    accuracy, score, cases = st.columns(3)
    accuracy.metric("Exactitud de gravedad", f"{measured['accuracy']:.1%}")
    score.metric("F1 macro de gravedad", f"{measured['macro_f1']:.3f}")
    cases.metric("Casos evaluados", metrics["test_size"])
    st.caption("Evaluación con la categoría sugerida por el primer modelo y casos sintéticos reservados.")
    labels = [PRIORITIES[level].label for level in metrics["levels"]]
    rows = [measured["by_level"][str(level)] for level in metrics["levels"]]
    table = pd.DataFrame(rows, index=labels).rename(columns={
        "precision": "Precisión", "recall": "Exhaustividad", "f1-score": "F1", "support": "Casos",
    })
    st.dataframe(table.round(3).rename_axis("Gravedad"), width="stretch")
    st.markdown("**Matriz de confusión de gravedad**")
    matrix = pd.DataFrame(measured["confusion_matrix"], index=labels, columns=labels)
    st.dataframe(matrix.rename_axis(index="Gravedad real", columns="Gravedad predicha"), width="stretch")
    st.caption("Filas: gravedad real. Columnas: gravedad predicha.")


def main():
    st.set_page_config(page_title="IncidentClass AI", layout="wide")
    st.title("IncidentClass AI")
    st.write("Clasificador inteligente de incidentes de soporte técnico")
    st.page_link("pages/1_Tickets.py", label="Abrir sistema de tickets")
    metrics = get_metrics()
    severity_metrics = get_severity_metrics()
    classifier, model, evaluation = st.tabs(["Clasificador", "Modelo de IA", "Evaluación"])
    with classifier:
        show_classifier()
    with model:
        show_model(metrics, severity_metrics)
    with evaluation:
        show_evaluation(metrics)
        show_severity_evaluation(severity_metrics)
    st.caption("Proyecto académico de Inteligencia Artificial · USAM · Datos sintéticos")


if __name__ == "__main__":
    main()
