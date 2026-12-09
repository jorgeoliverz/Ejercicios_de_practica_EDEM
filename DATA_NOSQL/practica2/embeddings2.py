import os
import re
import numpy as np
import matplotlib.pyplot as plt
from google import genai
from google.genai import types

PROJECT = os.environ["GCP_PROJECT_ID"]  # export GCP_PROJECT_ID=tu-proyecto
MODEL = "gemini-embedding-001"            # embeddings (europe-west1)
TOKENIZER_MODEL = "gemini-3-flash-preview"  # tokenizador (global)
DIMENSIONS = 768

TEXT = ("Esta es una prueba de embeddings. "
        "Embeddings son representaciones vectoriales. "
        "Los vectores cercanos representan textos con significado parecido. "
        "Me gusta el baloncesto. "
        "El baloncesto es un deporte de equipo que se juega con una pelota y dos canastas. "
        "Mi equipo favorito ganó el partido de ayer. "
        "Para hacer una paella necesitas arroz, azafrán y mucho cariño. "
        "La cocina mediterránea utiliza aceite de oliva y verduras frescas.")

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
    """Un vector de DIMENSIONS números por chunk, normalizado a longitud 1."""
    r = client_emb.models.embed_content(
        model=MODEL,
        contents=chunks,
        config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS),
    )
    v = np.array([e.values for e in r.embeddings])
    return v / np.linalg.norm(v, axis=1, keepdims=True)  # solo 3072 viene normalizado


# ───────────────────────── 4. COMPARACIÓN ─────────────────────────
def euclidiana(a, b):        # menor = más parecido
    return np.linalg.norm(a - b)

def dot_product(a, b):       # mayor = más parecido
    return np.dot(a, b)

def coseno_similarity(a, b):  # 1 = misma dirección
    return dot_product(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))

def coseno_diferencia(a, b):  # 0 = idéntico
    return 1 - coseno_similarity(a, b)


def matriz(f, vectores):
    return np.array([[f(a, b) for b in vectores] for a in vectores])

def imprimir_matriz(nombre, M):
    print(f"\n{nombre}")
    print("        " + "".join(f"  chunk {j}" for j in range(len(M))))
    for i, fila in enumerate(M):
        print(f"chunk {i} " + "".join(f"{x:>9.4f}" for x in fila))


# ───────────────────────── 5. VISUALIZACIÓN ─────────────────────────
def visualizar(chunks, vectores, archivo="matriz_similitud.png"):
    """Matriz de similitud semántica (coseno) + las otras 3 métricas."""
    etiquetas = [f"{i}: {c[:28]}…" for i, c in enumerate(chunks)]
    n = len(chunks)
    metricas = [
        ("Similitud coseno (1 = más parecido)", coseno_similarity, "viridis"),
        ("Distancia euclidiana (menor = más parecido)", euclidiana, "viridis_r"),
        ("Diferencia coseno (0 = idéntico)", coseno_diferencia, "viridis_r"),
        ("Dot product (mayor = más parecido)", dot_product, "viridis"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(15, 13))
    for ax, (titulo, f, cmap) in zip(axes.flat, metricas):
        M = matriz(f, vectores)
        im = ax.imshow(M, cmap=cmap)
        ax.set_title(titulo, fontsize=12)
        ax.set_xticks(range(n), range(n))
        ax.set_yticks(range(n), etiquetas, fontsize=8)
        lo, hi = M.min(), M.max()
        for i in range(n):
            for j in range(n):
                claro = (M[i, j] - lo) / (hi - lo + 1e-12)
                oscuro = claro > 0.5 if cmap == "viridis_r" else claro < 0.5
                ax.text(j, i, f"{M[i, j]:.2f}", ha="center", va="center",
                        fontsize=8, color="white" if oscuro else "black")
        fig.colorbar(im, ax=ax, fraction=0.046)
    fig.suptitle("Matriz de similitud semántica entre chunks", fontsize=15)
    plt.tight_layout()
    plt.savefig(archivo, dpi=120)
    print(f"\nGráfico guardado en {archivo}")
    plt.show()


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
    imprimir_matriz("Distancia euclidiana (menor = más parecido)", matriz(euclidiana, vectores))
    imprimir_matriz("Similitud coseno (1 = más parecido)", matriz(coseno_similarity, vectores))
    imprimir_matriz("Diferencia coseno = 1 - coseno (0 = idéntico)", matriz(coseno_diferencia, vectores))
    imprimir_matriz("Dot product (mayor = más parecido)", matriz(dot_product, vectores))

    # 5. Visualización
    visualizar(chunks, vectores)
