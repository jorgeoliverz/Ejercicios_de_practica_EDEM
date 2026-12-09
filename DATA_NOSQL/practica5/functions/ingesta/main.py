"""Pipeline 1: un archivo nuevo en gs://BUCKET/raw/ -> chunks -> embeddings -> BigQuery."""
import hashlib
import io
import os
import re
from datetime import datetime, timezone

import functions_framework
from google import genai
from google.cloud import bigquery, storage
from google.genai import types
from pypdf import PdfReader

PROJECT = os.environ["PROJECT_ID"]
TABLA = f'{PROJECT}.{os.environ["DATASET"]}.{os.environ["TABLE"]}'
MODELO = os.environ["EMBEDDING_MODEL"]
DIMS = int(os.environ["EMBEDDING_DIMENSIONS"])
MAX_CHARS = 900     # tamaño máximo de un chunk
LOTE = 20           # chunks por llamada de embeddings


def paginas(nombre, datos):
    """Devuelve [(n_pagina, texto)]. Soporta PDF, TXT y MD."""
    if nombre.lower().endswith(".pdf"):
        lector = PdfReader(io.BytesIO(datos))
        return [(i, p.extract_text() or "") for i, p in enumerate(lector.pages, 1)]
    return [(1, datos.decode("utf-8", errors="replace"))]


def chunking(texto):
    """Agrupa frases hasta MAX_CHARS."""
    frases = re.split(r"(?<=[.!?])\s+|\n{2,}", texto.strip())
    chunks, actual = [], ""
    for f in (x.strip() for x in frases if x.strip()):
        if actual and len(actual) + len(f) + 1 > MAX_CHARS:
            chunks.append(actual)
            actual = f
        else:
            actual = f"{actual} {f}".strip()
    if actual:
        chunks.append(actual)
    return chunks


def embeddings(textos):
    gen = genai.Client(vertexai=True, project=PROJECT, location=os.environ["EMBEDDING_LOCATION"])
    salida = []
    for i in range(0, len(textos), LOTE):
        r = gen.models.embed_content(
            model=MODELO, contents=textos[i:i + LOTE],
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_DOCUMENT", output_dimensionality=DIMS))
        for e in r.embeddings:
            norma = sum(x * x for x in e.values) ** 0.5
            salida.append([x / norma for x in e.values])  # normalizado: coseno = dot
    return salida


@functions_framework.cloud_event
def ingesta(evento):
    bucket, nombre = evento.data["bucket"], evento.data["name"]
    if not nombre.startswith("raw/") or not nombre.lower().endswith((".pdf", ".txt", ".md")):
        print(f"Ignorado: {nombre}")
        return

    datos = storage.Client().bucket(bucket).blob(nombre).download_as_bytes()
    documento = os.path.basename(nombre)

    filas_texto = []   # (pagina, chunk_index, texto)
    for pagina, texto in paginas(nombre, datos):
        for n, c in enumerate(chunking(texto)):
            filas_texto.append((pagina, n, c))
    if not filas_texto:
        print(f"{nombre}: sin texto extraíble (¿PDF escaneado?)")
        return

    vectores = embeddings([t for _, _, t in filas_texto])
    ahora = datetime.now(timezone.utc).isoformat()
    filas = [{
        "chunk_id": hashlib.sha256(f"{documento}|{p}|{n}".encode()).hexdigest()[:20],
        "documento": documento, "pagina": p, "chunk_text": t,
        "embedding": v, "creado_en": ahora,
    } for (p, n, t), v in zip(filas_texto, vectores)]

    bq = bigquery.Client(project=PROJECT, location=os.environ["BQ_LOCATION"])
    # Idempotente: reemplaza lo que hubiera de ese documento
    bq.query(f"DELETE FROM `{TABLA}` WHERE documento = @d", job_config=bigquery.QueryJobConfig(
        query_parameters=[bigquery.ScalarQueryParameter("d", "STRING", documento)])).result()
    # Load job (gratis), no streaming inserts
    bq.load_table_from_json(filas, TABLA, job_config=bigquery.LoadJobConfig(
        write_disposition="WRITE_APPEND",
        schema=bq.get_table(TABLA).schema)).result()
    print(f"{documento}: {len(filas)} chunks cargados en {TABLA}")
