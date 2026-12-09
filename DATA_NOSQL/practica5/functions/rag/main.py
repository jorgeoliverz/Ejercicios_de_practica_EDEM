"""Pipeline 2: pregunta -> búsqueda semántica en BigQuery -> ChatGPT/Gemini -> respuesta con fuentes."""
import os

import functions_framework
import requests
from google import genai
from google.cloud import bigquery
from google.genai import types

PROJECT = os.environ["PROJECT_ID"]
TABLA = f'{PROJECT}.{os.environ["DATASET"]}.{os.environ["TABLE"]}'
DIMS = int(os.environ["EMBEDDING_DIMENSIONS"])
PROVIDER = os.environ["LLM_PROVIDER"]
MAX_K = 8

SISTEMA = (
    "Eres un asistente que responde SOLO con la información de los fragmentos del contexto. "
    "Cita las fuentes con su número entre corchetes, por ejemplo [1]. "
    "Si el contexto no contiene la respuesta, di exactamente: "
    "'No hay información suficiente en los documentos.' No inventes datos."
)

SQL = f"""
SELECT chunk_id, documento, pagina, chunk_text,
       1 - ML.DISTANCE(embedding, @q, 'COSINE') AS similitud
FROM `{TABLA}`
ORDER BY similitud DESC
LIMIT @k
"""


def embedding_pregunta(pregunta):
    gen = genai.Client(vertexai=True, project=PROJECT, location=os.environ["EMBEDDING_LOCATION"])
    r = gen.models.embed_content(
        model=os.environ["EMBEDDING_MODEL"], contents=pregunta,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_QUERY", output_dimensionality=DIMS))
    v = r.embeddings[0].values
    norma = sum(x * x for x in v) ** 0.5
    return [x / norma for x in v]


def recuperar(pregunta, k):
    bq = bigquery.Client(project=PROJECT, location=os.environ["BQ_LOCATION"])
    job = bq.query(SQL, job_config=bigquery.QueryJobConfig(
        query_parameters=[bigquery.ArrayQueryParameter("q", "FLOAT64", embedding_pregunta(pregunta)),
                          bigquery.ScalarQueryParameter("k", "INT64", k)],
        maximum_bytes_billed=int(os.environ["MAX_BYTES_BILLED"]),  # tope de coste
        use_query_cache=True))
    return [dict(f) for f in job.result()]


def prompt(pregunta, fuentes):
    contexto = "\n\n".join(
        f"[{i}] ({f['documento']}, pág. {f['pagina']})\n{f['chunk_text']}"
        for i, f in enumerate(fuentes, 1))
    return f"CONTEXTO:\n{contexto}\n\nPREGUNTA: {pregunta}"


def responder_gemini(texto):
    gen = genai.Client(vertexai=True, project=PROJECT, location=os.environ["GEMINI_LOCATION"])
    r = gen.models.generate_content(
        model=os.environ["GEMINI_MODEL"], contents=texto,
        config=types.GenerateContentConfig(system_instruction=SISTEMA, temperature=0.1))
    return r.text


def responder_openai(texto):
    r = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
        json={"model": os.environ["OPENAI_MODEL"], "temperature": 0.1,
              "messages": [{"role": "system", "content": SISTEMA},
                           {"role": "user", "content": texto}]},
        timeout=90)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


@functions_framework.http
def rag(request):
    cuerpo = request.get_json(silent=True) or {}
    pregunta = (cuerpo.get("pregunta") or "").strip()
    if not pregunta:
        return {"error": "Falta el campo 'pregunta'"}, 400
    k = max(1, min(int(cuerpo.get("k", 4)), MAX_K))

    fuentes = recuperar(pregunta, k)
    if not fuentes:
        return {"respuesta": "No hay documentos cargados todavía.", "fuentes": []}

    texto = prompt(pregunta, fuentes)
    respuesta = responder_openai(texto) if PROVIDER == "openai" else responder_gemini(texto)
    return {
        "respuesta": respuesta,
        "proveedor": PROVIDER,
        "fuentes": [{"n": i, "documento": f["documento"], "pagina": f["pagina"],
                     "similitud": round(f["similitud"], 4), "texto": f["chunk_text"]}
                    for i, f in enumerate(fuentes, 1)],
    }
