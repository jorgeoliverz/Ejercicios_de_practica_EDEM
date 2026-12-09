import os
from google import genai

modelos = {
    "gemini-embedding-001": "europe-west1",
    "gemini-embedding-2": "global",
}

for modelo, region in modelos.items():
    client = genai.Client(
        vertexai = True,
        project = os.environ["GCP_PROJECT_ID"],
        location = region,
    )
    respuesta = client.models.embed_content(
        model = modelo,
        contents = "Esta es una prueba de embeddings.",
    )
    vector = respuesta.embeddings[0].values
    print(f"{modelo} ({region}): acceso correcto; {len(vector)} dimensiones")