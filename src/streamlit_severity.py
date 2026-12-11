import streamlit as st

from src.severity import SEVERITY_MODEL, load_severity_model


@st.cache_resource(show_spinner=False)
def _cached_severity_model(revision):
    return load_severity_model()


def severity_model_for_app():
    try:
        info = SEVERITY_MODEL.stat()
        return _cached_severity_model((info.st_mtime_ns, info.st_size))
    except Exception:
        return None
