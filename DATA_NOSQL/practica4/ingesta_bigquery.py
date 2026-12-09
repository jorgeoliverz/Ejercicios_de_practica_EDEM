"""Script 1: genera embeddings (texto, imágenes y páginas de PDF) y los carga en BigQuery."""
import io
from pathlib import Path
import numpy as np
from google import genai
from google.cloud import bigquery
from google.genai import types
from pypdf import PdfReader, PdfWriter

from config_bq import *

AQUI = Path(__file__).parent.parent / "practica3"  # imágenes y PDF viven en practica3

TEXTOS = [
    "Me gusta el baloncesto y encestar triples con mis amigos.",
    "Para hacer una paella necesitas arroz, azafrán y mucho cariño.",
    "Los embeddings son vectores que representan el significado.",
]
IMAGENES = ["baloncesto.png", "paella.png", "vectores.png"]
PDF = AQUI / "documento_aleatorio.pdf"


def items():
    """Devuelve [(tipo, origen, contenido_legible, Part)]."""
    for i, t in enumerate(TEXTOS):
        yield "texto", f"texto_{i}", t, types.Part.from_text(text=t)
    for n in IMAGENES:
        data = (AQUI / "imagenes" / n).read_bytes()
        yield "imagen", n, f"imagenes/{n}", types.Part.from_bytes(data=data, mime_type="image/png")
    lector = PdfReader(PDF)  # una página de PDF = un chunk
    for p, pagina in enumerate(lector.pages, 1):
        w = PdfWriter(); w.add_page(pagina)
        buf = io.BytesIO(); w.write(buf)
        resumen = (pagina.extract_text() or "").strip().replace("\n", " ")[:300]
        yield "pdf", f"{PDF.name}#p{p}", resumen, types.Part.from_bytes(
            data=buf.getvalue(), mime_type="application/pdf")


def embedding(part, client):
    r = client.models.embed_content(
        model=MODEL, contents=types.Content(parts=[part]),
        config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS))
    v = np.array(r.embeddings[0].values)
    return (v / np.linalg.norm(v)).tolist()  # normalizado: coseno = dot product


if __name__ == "__main__":
    gen = genai.Client(vertexai=True, project=PROJECT, location=EMB_LOCATION)
    bq = bigquery.Client(project=PROJECT, location=BQ_LOCATION)

    filas = []
    for k, (tipo, origen, contenido, part) in enumerate(items()):
        filas.append({"id": k, "tipo": tipo, "origen": origen,
                      "contenido": contenido, "embedding": embedding(part, gen)})
        print(f"  [{k}] {tipo:<6} {origen}")

    bq.create_dataset(bigquery.Dataset(f"{PROJECT}.{DATASET}"), exists_ok=True)
    esquema = [
        bigquery.SchemaField("id", "INT64"),
        bigquery.SchemaField("tipo", "STRING"),
        bigquery.SchemaField("origen", "STRING"),
        bigquery.SchemaField("contenido", "STRING"),
        bigquery.SchemaField("embedding", "FLOAT64", mode="REPEATED"),
    ]
    config = bigquery.LoadJobConfig(
        schema=esquema, write_disposition="WRITE_TRUNCATE",  # recarga limpia
        clustering_fields=["tipo"])  # filtrar por tipo escanea menos datos
    # load job (gratis), no insert en streaming (de pago)
    bq.load_table_from_json(filas, TABLA_COMPLETA, job_config=config).result()
    print(f"\n{len(filas)} filas cargadas en {TABLA_COMPLETA}")
