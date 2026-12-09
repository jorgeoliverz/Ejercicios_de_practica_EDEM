"""Script 2: búsqueda semántica en BigQuery minimizando el coste.

Ahorro de coste:
  1. Embedding de la consulta cacheado en disco (no repite la llamada a la API).
  2. La similitud se calcula en BigQuery con ML.DISTANCE y el vector como parámetro
     (sin modelos remotos ni ML.GENERATE_EMBEDDING, que cuestan más).
  3. Solo se seleccionan las columnas necesarias (nunca SELECT *) y LIMIT pequeño.
  4. Dry run previo: muestra los bytes que se facturarían antes de ejecutar.
  5. maximum_bytes_billed: si la consulta superara el tope, BigQuery la rechaza.
  6. Caché de resultados de BigQuery activa (repetir la misma consulta es gratis).
  7. Filtro opcional por tipo: la tabla está clusterizada por esa columna.
"""
import hashlib
import json
from pathlib import Path
import numpy as np
from google import genai
from google.cloud import bigquery
from google.genai import types

from config_bq import *

CACHE = Path(__file__).parent / ".cache_consultas.json"
TOPE_BYTES = 10 * 1024 * 1024   # 10 MB (BigQuery factura mínimo 10 MB por consulta)
TOP_K = 3

SQL = f"""
SELECT id, tipo, origen, contenido,
       1 - ML.DISTANCE(embedding, @q, 'COSINE') AS similitud
FROM `{TABLA_COMPLETA}`
{{filtro}}
ORDER BY similitud DESC
LIMIT @k
"""


def embedding_consulta(texto):
    """Embedding de la consulta, con caché en disco."""
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    clave = hashlib.sha256(f"{MODEL}|{DIMENSIONS}|{texto}".encode()).hexdigest()
    if clave in cache:
        print("  (embedding recuperado de caché, sin llamar a la API)")
        return cache[clave]
    gen = genai.Client(vertexai=True, project=PROJECT, location=EMB_LOCATION)
    r = gen.models.embed_content(
        model=MODEL, contents=texto,
        config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS))
    v = np.array(r.embeddings[0].values)
    v = (v / np.linalg.norm(v)).tolist()
    cache[clave] = v
    CACHE.write_text(json.dumps(cache))
    return v


def buscar(bq, texto, tipo=None, k=TOP_K):
    params = [bigquery.ArrayQueryParameter("q", "FLOAT64", embedding_consulta(texto)),
              bigquery.ScalarQueryParameter("k", "INT64", k)]
    filtro = ""
    if tipo:
        filtro = "WHERE tipo = @tipo"
        params.append(bigquery.ScalarQueryParameter("tipo", "STRING", tipo))
    sql = SQL.format(filtro=filtro)

    # Dry run: no cuesta nada, estima los bytes
    seco = bq.query(sql, job_config=bigquery.QueryJobConfig(
        query_parameters=params, dry_run=True, use_query_cache=False))
    print(f"  Dry run: {seco.total_bytes_processed:,} bytes a procesar")

    job = bq.query(sql, job_config=bigquery.QueryJobConfig(
        query_parameters=params, use_query_cache=True,
        maximum_bytes_billed=TOPE_BYTES))
    filas = list(job.result())
    print(f"  Facturado: {job.total_bytes_billed or 0:,} bytes"
          f"{' (caché de BigQuery, gratis)' if job.cache_hit else ''}")

    print(f"\nResultados para {texto!r}" + (f" (solo {tipo})" if tipo else ""))
    for n, f in enumerate(filas, 1):
        print(f"  {n}. {f.similitud:.4f}  [{f.tipo}] {f.origen}: {f.contenido[:80]}")


if __name__ == "__main__":
    bq = bigquery.Client(project=PROJECT, location=BQ_LOCATION)
    print("Escribe una consulta. Para filtrar por tipo: 'texto: ...', 'imagen: ...', 'pdf: ...'. Vacío = salir.")
    while True:
        entrada = input("\n> ").strip()
        if not entrada:
            break
        tipo = None
        if ":" in entrada and entrada.split(":", 1)[0] in ("texto", "imagen", "pdf"):
            tipo, entrada = (s.strip() for s in entrada.split(":", 1))
        buscar(bq, entrada, tipo)
