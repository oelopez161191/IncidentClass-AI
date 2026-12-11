from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "data" / "incidents.csv"
MODEL = ROOT / "models" / "incident_classifier.joblib"
REPORTS = ROOT / "reports"
CATEGORIES = ("Redes", "Software", "Hardware", "Seguridad", "Base de datos")
