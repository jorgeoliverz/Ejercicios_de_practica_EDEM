import os
import re
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from PIL import Image
from google import genai
from google.genai import types

PROJECT = os.environ["GCP_PROJECT_ID"]  # export GCP_PROJECT_ID=tu-proyecto
MODEL = "gemini-embedding-2"                # embeddings multimodal (global)
TOKENIZER_MODEL = "gemini-3-flash-preview"  # tokenizador (global)
DIMENSIONS = 768

IMG_DIR = Path(__file__).parent / "imagenes"

# 3 textos + 3 imágenes (los mismos temas, para ver si el modelo los une)
TEXT = ("Me gusta el baloncesto y encestar triples con mis amigos. "
        "Para hacer una paella necesitas arroz, azafrán y mucho cariño. "
        "Los embeddings son vectores que representan el significado.")
IMAGENES = ["baloncesto.png", "paella.png", "vectores.png"]

client = genai.Client(vertexai=True, project=PROJECT, location="global")


# ───────────────────────── 1. CHUNKING ─────────────────────────
def chunking(texto, imagenes):
    """Texto -> una frase por chunk. Imagen -> una imagen por chunk."""
    frases = [c.strip() for c in re.split(r"(?<=[.!?])\s+", texto) if c.strip()]
    chunks = [{"tipo": "texto", "nombre": f, "contenido": f} for f in frases]
    chunks += [{"tipo": "imagen", "nombre": n, "contenido": Image.open(IMG_DIR / n)}
               for n in imagenes]
    return chunks


# ───────────────────────── 2. TOKENIZACIÓN ─────────────────────────
def a_part(chunk):
    """Convierte un chunk en el formato que entiende Gemini."""
    if chunk["tipo"] == "texto":
        return types.Part.from_text(text=chunk["contenido"])
    ruta = IMG_DIR / chunk["nombre"]
    return types.Part.from_bytes(data=ruta.read_bytes(), mime_type="image/png")

def tokenizar(chunk):
    """Texto: tokens reales (id, token). Imagen: solo se puede contar los tokens."""
    if chunk["tipo"] == "texto":
        info = client.models.compute_tokens(
            model=TOKENIZER_MODEL, contents=chunk["contenido"]).tokens_info[0]
        return list(zip(info.token_ids,
                        [t.decode("utf-8", errors="replace") for t in info.tokens]))
    total = client.models.count_tokens(
        model=TOKENIZER_MODEL, contents=types.Content(parts=[a_part(chunk)])).total_tokens
    return total


# ───────────────────────── 3. EMBEDDING ─────────────────────────
def embedding(chunks):
    """Un vector por chunk (texto o imagen), en el mismo espacio, normalizado."""
    vectores = []
    for c in chunks:  # uno a uno: si se envían juntos, se mezclan en un solo vector
        r = client.models.embed_content(
            model=MODEL,
            contents=types.Content(parts=[a_part(c)]),
            config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS),
        )
        vectores.append(r.embeddings[0].values)
    v = np.array(vectores)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


# ───────────────────────── 4. COMPARACIÓN ─────────────────────────
def euclidiana(a, b):         # menor = más parecido
    return np.linalg.norm(a - b)

def dot_product(a, b):        # mayor = más parecido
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
def etiqueta(i, c):
    return f"{i}: [{'T' if c['tipo'] == 'texto' else 'IMG'}] {c['nombre'][:26]}"

def visualizar(chunks, vectores, archivo="matriz_similitud.png"):
    """Matriz de similitud semántica (coseno) + las otras 3 métricas."""
    etiquetas = [etiqueta(i, c) for i, c in enumerate(chunks)]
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
    fig.suptitle("Matriz de similitud semántica: texto + imágenes", fontsize=15)
    plt.tight_layout()
    plt.savefig(archivo, dpi=120)
    print(f"\nGráfico guardado en {archivo}")
    plt.show()


# ───────────────────────── 6. BÚSQUEDA ─────────────────────────
def buscar(consulta, chunks, vectores, top=3):
    """Embedding de la consulta y ranking de chunks por similitud coseno."""
    q = embedding([{"tipo": "texto", "nombre": consulta, "contenido": consulta}])[0]
    sims = [coseno_similarity(q, v) for v in vectores]
    orden = np.argsort(sims)[::-1][:top]
    print(f"\nResultados más parecidos a: {consulta!r}")
    for puesto, i in enumerate(orden, 1):
        c = chunks[i]
        desc = c["nombre"] if c["tipo"] == "imagen" else c["contenido"]
        print(f"  {puesto}. {sims[i]:.4f}  [{'IMG' if c['tipo'] == 'imagen' else 'T'}] {desc}")


if __name__ == "__main__":
    # 1. Chunking
    chunks = chunking(TEXT, IMAGENES)
    print("=== 1. CHUNKING ===")
    for i, c in enumerate(chunks):
        print(f"  [{i}] {c['tipo']:<6} {c['nombre']}")

    # 2. Tokenización
    print("\n=== 2. TOKENIZACIÓN ===")
    for i, c in enumerate(chunks):
        t = tokenizar(c)
        if c["tipo"] == "texto":
            print(f"  [{i}] {len(t)} tokens: " + " | ".join(f"{tok!r}:{n}" for n, tok in t))
        else:
            print(f"  [{i}] imagen {c['nombre']}: {t} tokens (no se pueden ver, solo contar)")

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

    # 6. Búsqueda interactiva
    print("\n=== 6. BÚSQUEDA ===")
    while True:
        consulta = input("\nEscribe una consulta (vacío para salir): ").strip()
        if not consulta:
            break
        buscar(consulta, chunks, vectores)
