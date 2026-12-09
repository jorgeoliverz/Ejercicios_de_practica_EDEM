import os
import re
import numpy as np
from google import genai
from google.genai import types

PROJECT = os.environ["GCP_PROJECT_ID"]  # export GCP_PROJECT_ID=tu-proyecto
MODEL = "gemini-embedding-001"            # embeddings (europe-west1)
TOKENIZER_MODEL = "gemini-3-flash-preview"  # tokenizador (global)
DIMENSIONS = 768

TEXT = ("Esta es una prueba de embeddings. "
        "Embeddings son representaciones vectoriales. "
        "Me gusta el baloncesto")

client_emb = genai.Client(vertexai=True, project=PROJECT, location="europe-west1")
client_tok = genai.Client(vertexai=True, project=PROJECT, location="global")


# ───────────────────────── 1. CHUNKING ─────────────────────────
def chunking(texto):
    """Divide el texto en frases."""
    return [c.strip() for c in re.split(r"(?<=[.!?])\s+", texto) if c.strip()]


# ───────────────────────── 2. TOKENIZACIÓN ─────────────────────────
def tokenizar(chunk):
    """Tokenizador real de Gemini: devuelve [(id, token), ...]."""
    info = client_tok.models.compute_tokens(
        model=TOKENIZER_MODEL, contents=chunk).tokens_info[0]
    tokens = [t.decode("utf-8", errors="replace") for t in info.tokens]
    return list(zip(info.token_ids, tokens))


# ───────────────────────── 3. EMBEDDING ─────────────────────────
def embedding(chunks):
    """Un vector de DIMENSIONS números por chunk."""
    r = client_emb.models.embed_content(
        model=MODEL,
        contents=chunks,
        config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS),
    )
    return np.array([e.values for e in r.embeddings])


# ───────────────────────── 4. COMPARACIÓN ─────────────────────────
def euclidiana(a, b):        # menor = más parecido
    return np.linalg.norm(a - b)

def dot_product(a, b):       # mayor = más parecido
    return np.dot(a, b)

def coseno_similarity(a, b):  # 1 = misma dirección
    return dot_product(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))

def coseno_diferencia(a, b):  # 0 = idéntico
    return 1 - coseno_similarity(a, b)


def imprimir_matriz(nombre, f, vectores):
    print(f"\n{nombre}")
    print("        " + "".join(f"  chunk {j}" for j in range(len(vectores))))
    for i, a in enumerate(vectores):
        fila = "".join(f"{f(a, b):>9.4f}" for b in vectores)
        print(f"chunk {i} {fila}")


if __name__ == "__main__":
    # 1. Chunking
    chunks = chunking(TEXT)
    print("=== 1. CHUNKING ===")
    for i, c in enumerate(chunks):
        print(f"  [{i}] {c}")

    # 2. Tokenización
    print("\n=== 2. TOKENIZACIÓN ===")
    for i, c in enumerate(chunks):
        pares = tokenizar(c)
        print(f"  [{i}] {len(pares)} tokens: " + " | ".join(f"{t!r}:{n}" for n, t in pares))

    # 3. Embedding
    vectores = embedding(chunks)
    print("\n=== 3. EMBEDDING ===")
    print(f"  {vectores.shape[0]} vectores de {vectores.shape[1]} dimensiones")
    for i, v in enumerate(vectores):
        print(f"  [{i}] {np.round(v[:5], 4)} ...")

    # 4. Comparación
    print("\n=== 4. COMPARACIÓN ===")
    imprimir_matriz("Distancia euclidiana (menor = más parecido)", euclidiana, vectores)
    imprimir_matriz("Similitud coseno (1 = más parecido)", coseno_similarity, vectores)
    imprimir_matriz("Diferencia coseno = 1 - coseno (0 = idéntico)", coseno_diferencia, vectores)
    imprimir_matriz("Dot product (mayor = más parecido)", dot_product, vectores)
