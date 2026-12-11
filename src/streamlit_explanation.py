from math import fsum

import altair as alt
import pandas as pd
import streamlit as st

from src.decision_explanation import Decision, explain_category, explain_severity
from src.tickets import PRIORITIES

MAX_BARS = 8


def _label(value: str | int) -> str:
    return PRIORITIES[value].label if isinstance(value, int) else value


def _show_decision(decision: Decision):
    winner, runner_up = _label(decision.winner), _label(decision.runner_up)
    st.write(f"**{winner} frente a {runner_up}**")
    st.dataframe(
        pd.DataFrame(
            [(_label(label), probability, score) for label, probability, score in decision.scores],
            columns=["Opción", "Probabilidad", "Puntaje"],
        ),
        column_config={
            "Probabilidad": st.column_config.NumberColumn(format="percent"),
            "Puntaje": st.column_config.NumberColumn(format="%.4f"),
        },
        hide_index=True,
        width="stretch",
    )

    terms = [item for item in decision.contributions if item.source == "Texto"]
    categories = [item for item in decision.contributions if item.source == "Categoría"]
    text_margin = fsum(item.margin for item in terms)
    if categories:
        category_margin = fsum(item.margin for item in categories)
        st.caption(f"Aporte total del texto {text_margin:+.4f} · Aporte de la categoría {category_margin:+.4f}")
    else:
        st.caption(f"Aporte total del texto {text_margin:+.4f}")
    st.caption(f"Diferencia inicial del modelo {decision.intercept:+.4f} · Margen final {decision.margin:+.4f}")
    if not terms:
        st.info("El vocabulario del modelo no reconoció términos en esta descripción.")

    selected = sorted(terms, key=lambda item: abs(item.margin), reverse=True)[:MAX_BARS] + categories
    if not selected:
        return
    plotted = pd.DataFrame([
        {
            "Entrada": f"Categoría: {item.label}" if item.source == "Categoría" else item.label,
            "Valor de entrada": item.value,
            "Aporte": item.margin,
            "Favorece": winner if item.margin >= 0 else runner_up,
        }
        for item in selected
    ])
    st.caption(
        f"Las barras positivas favorecen a {winner} y las negativas a {runner_up}. "
        "Se muestran los términos de mayor aporte absoluto. El valor de entrada del texto es su TF-IDF."
    )
    labels = plotted["Entrada"].tolist()
    bars = alt.Chart(plotted).mark_bar().encode(
        x=alt.X("Aporte:Q", title="Aporte al margen de decisión", scale=alt.Scale(zero=True)),
        y=alt.Y("Entrada:N", title=None, sort=labels, axis=alt.Axis(labelLimit=340)),
        color=alt.Color(
            "Favorece:N", scale=alt.Scale(domain=[winner, runner_up], range=["#2AC7AD", "#F3A264"]),
            legend=None,
        ),
        tooltip=[
            "Entrada:N", alt.Tooltip("Valor de entrada:Q", format=".4f"),
            alt.Tooltip("Aporte:Q", format="+.4f"),
        ],
    )
    origin = alt.Chart(pd.DataFrame({"Cero": [0]})).mark_rule(color="#9BAAB7").encode(x="Cero:Q")
    st.altair_chart((bars + origin).properties(height=max(90, 27 * len(labels))), width="stretch")
    st.dataframe(
        plotted[["Entrada", "Valor de entrada", "Aporte"]],
        column_config={
            "Valor de entrada": st.column_config.NumberColumn(format="%.4f"),
            "Aporte": st.column_config.NumberColumn(format="%.4f"),
        },
        hide_index=True,
        width="stretch",
    )


def show_explanation(category_model, severity_model, description: str, category: str):
    with st.expander("Ver decisión de la IA"):
        st.caption("El margen compara las dos opciones más probables. Los aportes son diferencias de puntaje.")
        st.markdown("**1. Modelo de categoría**")
        st.caption("El modelo representa los términos reconocidos mediante TF-IDF.")
        try:
            _show_decision(explain_category(category_model, description))
        except (AttributeError, KeyError, TypeError, ValueError):
            st.info("El modelo cargado no permite mostrar los aportes de categoría.")
        st.markdown("**2. Modelo de gravedad**")
        st.caption(f"Recibe la descripción y la categoría sugerida de {category}.")
        if severity_model is None:
            st.info("El modelo de gravedad no está disponible para este análisis.")
            return
        try:
            _show_decision(explain_severity(severity_model, description, category))
        except (AttributeError, KeyError, TypeError, ValueError):
            st.info("El modelo cargado no permite mostrar los aportes de gravedad.")
