import os
PROJECT = os.environ["GCP_PROJECT_ID"]  # export GCP_PROJECT_ID=tu-proyecto
DATASET = "embeddings_demo"
TABLE = "documentos"
BQ_LOCATION = "EU"

MODEL = "gemini-embedding-2"   # modelo de embeddings multimodal (región global)
EMB_LOCATION = "global"
DIMENSIONS = 768

TABLA_COMPLETA = f"{PROJECT}.{DATASET}.{TABLE}"
