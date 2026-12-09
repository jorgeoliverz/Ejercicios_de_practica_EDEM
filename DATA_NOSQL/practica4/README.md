# Práctica 4 — Buscar documentos con embeddings y BigQuery

## El reto

Vas a construir un buscador semántico con tus propios documentos. Primero cargarás textos en BigQuery y generarás un embedding para cada fragmento. Después escribirás una pregunta en SQL y recuperarás los fragmentos más relacionados junto con su documento y página de origen.

Puedes empezar con los cuatro documentos ficticios incluidos o preparar directamente un PDF propio con texto seleccionable. Los dos recorridos se explican en el [paso 5](#5-preparar-los-primeros-chunks) y continúan con la misma carga y búsqueda en BigQuery.

**Qué aprenderás:** corpus y chunks; extracción de texto; embeddings de documentos y consultas; almacenamiento en `ARRAY<FLOAT64>`; distancia coseno; búsqueda vectorial y trazabilidad de las fuentes.

## Antes de empezar: el mapa

```text
UNA VEZ POR DOCUMENTO

Textos o PDF → páginas y chunks → BigQuery: chunks_originales
                                          ↓
                      Gemini: RETRIEVAL_DOCUMENT, 768 dimensiones
                                          ↓
                           BigQuery: chunks_embeddings

POR CADA PREGUNTA

Pregunta en SQL → Gemini: RETRIEVAL_QUERY, 768 dimensiones
                                          ↓
                      VECTOR_SEARCH compara con los chunks guardados
                                          ↓
                      Fragmentos, fuentes y distancia/similitud coseno
```

Un *embedding* representa un texto mediante una lista de números. Se utiliza para buscar por significado. El modelo de embeddings no redacta una respuesta: esta práctica **recupera y muestra fragmentos**, con sus fuentes. La generación de una respuesta redactada sería otro paso de un sistema RAG.

Usamos `gemini-embedding-001`, como en las prácticas anteriores. El modelo remoto de BigQuery es una referencia al servicio gestionado por Google: no estás entrenando el modelo ni desplegando una máquina.

## Archivos

| Ruta | Función |
| --- | --- |
| `datos/ejemplos/` | Cuatro textos ficticios: almacenamiento, analítica, documentos y seguridad. |
| `datos/documentos/` | Carpeta local para tus propios PDF; sus archivos se ignoran en Git. |
| `scripts/preparar_pdf.py` | Divide los textos o PDF en chunks y crea un archivo JSONL. |
| `scripts/cargar_chunks.py` | Carga los chunks en BigQuery sin reemplazar los existentes. |
| `sql/01_crear_tablas.sql` | Crea las tablas de fragmentos, vectores y diagnóstico. |
| `sql/02_crear_modelo.sql` | Crea la referencia de BigQuery al modelo de embeddings. |
| `sql/03_generar_embeddings.sql` | Genera y guarda vectores de documentos por lotes. |
| `sql/04_explorar_datos.sql` | Inspecciona chunks, vectores y errores. |
| `sql/05_busqueda_semantica.sql` | Permite escribir una pregunta y recuperar fragmentos. |
| `README_ALUMNOS.md` | Retos y preguntas para trabajar la teoría y el código. |

## 1. Preparar Google Cloud

Necesitas Python 3.10 o superior, Google Cloud CLI (`gcloud` y `bq`) y un proyecto de Google Cloud de prácticas con facturación activa. El proyecto debe permitirte crear datasets, tablas, trabajos y conexiones de BigQuery, y usar Vertex AI. Un administrador puede realizar los pasos de creación o permisos si tu cuenta no los tiene.

**Costes:** se pueden facturar las llamadas al modelo de Vertex AI, el procesamiento de consultas y el almacenamiento en BigQuery. Comienza con los cuatro textos incluidos y configura un presupuesto o alerta si tu proyecto lo permite. Una alerta no detiene automáticamente el gasto. No subas datos privados o no autorizados: el contenido de los chunks se almacena en BigQuery y se envía al modelo.

En la terminal, sustituye `ID_DE_TU_PROYECTO` por el ID real:

```bash
gcloud auth login
gcloud config set project ID_DE_TU_PROYECTO
gcloud services enable bigquery.googleapis.com bigqueryconnection.googleapis.com aiplatform.googleapis.com
gcloud auth application-default login
gcloud auth application-default set-quota-project ID_DE_TU_PROYECTO
```

El usuario necesita permisos para crear trabajos y leer/escribir tablas; `roles/bigquery.jobUser` y `roles/bigquery.dataEditor` son roles habituales. Crear la conexión, delegarla al modelo y conceder roles IAM requiere permisos adicionales. La conexión tendrá su **propia cuenta de servicio**, diferente de tu usuario. Para detalles, consulta la [guía de Google de embeddings en BigQuery](https://docs.cloud.google.com/bigquery/docs/generate-text-embedding).

> **Teoría — autenticación y autorización:** las credenciales locales identifican a la persona que carga datos y ejecuta trabajos. La cuenta de servicio de la conexión es la identidad con la que BigQuery accede a Vertex AI para generar embeddings.

## 2. Crear el dataset y la conexión

### Crear el dataset

1. Abre [BigQuery en Google Cloud Console](https://console.cloud.google.com/bigquery) y selecciona tu proyecto.
2. En **Explorer**, abre el menú del proyecto y selecciona **Create dataset**.
3. Usa el ID `practica_embeddings` y la ubicación regional `europe-west1` (Bélgica). Créalo.
4. En los ajustes del editor de consultas, selecciona también `europe-west1` como ubicación de procesamiento.

Usa un dataset de prácticas aislado. No reutilices uno ajeno con los mismos nombres de tablas o modelo sin comprobar antes su contenido.

### Crear la conexión de Cloud Resource

1. En BigQuery, en **Explorer → Connections**, selecciona **Create connection**. Según la interfaz, puede aparecer en **Add → Connections to external data sources**.
2. Elige el tipo **Cloud Resource** para modelos remotos de Vertex AI.
3. Ponle el ID `practica_vertex` y la ubicación `europe-west1`; crea la conexión.
4. Abre los detalles de la conexión y copia su **Service account ID**.
5. Ve a **IAM y administración → IAM → Conceder acceso**. Añade esa cuenta de servicio y asígnale el rol **Vertex AI User** (`roles/aiplatform.user`) en el proyecto donde se llama al modelo. Si no puedes modificar IAM, pide al administrador que lo haga.

Dataset, conexión y trabajo de consulta deben utilizar ubicaciones compatibles. Esta práctica usa `europe-west1` para los tres. Si ya tienes una conexión con el mismo ID en otra región, necesitas crear la conexión de esta práctica también en `europe-west1` y conceder permisos a su cuenta de servicio. Si el proyecto tiene restricciones de residencia de datos, consulta al administrador antes de utilizar documentos propios. [Ubicaciones de modelos remotos en BigQuery](https://docs.cloud.google.com/bigquery/docs/locations).

> **Teoría — conexión:** BigQuery sabe qué modelo llamar gracias al modelo remoto. La conexión proporciona la identidad y los permisos para llegar a Vertex AI. El texto se almacena en BigQuery y se envía al servicio de embeddings durante la generación.

## 3. Preparar Python y la configuración

Desde la carpeta `NoSql_day2/practica_cuenta_propia/practica_4`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

En Windows PowerShell, utiliza `.venv\Scripts\Activate.ps1` para activar el entorno. Si todavía no tienes un archivo `.env` en esta carpeta, crea uno:

```bash
cp .env.example .env
```

Edita `.env` con tus valores:

```dotenv
GOOGLE_CLOUD_PROJECT=ID_DE_TU_PROYECTO
GOOGLE_CLOUD_LOCATION=europe-west1
BIGQUERY_DATASET=practica_embeddings
```

El archivo de configuración no contiene tus credenciales. Los scripts utilizan Application Default Credentials del paso 1. Las variables ya exportadas en la terminal tienen prioridad sobre `.env`. Si ya tenías un `.env` creado para esta práctica, actualiza `GOOGLE_CLOUD_LOCATION=europe-west1`; si la terminal conserva la región anterior, ejecuta `unset GOOGLE_CLOUD_LOCATION` antes de continuar o actualízala también allí. El `.env`, los PDF propios y `resultados/` están excluidos de Git.

## 4. Crear tablas y modelo

Abre `sql/01_crear_tablas.sql` en tu editor. Sustituye **todas** las apariciones de `TU_PROYECTO` por el ID real, copia el contenido en el editor de BigQuery y ejecútalo como un script completo en `europe-west1`.

Esto crea estas tablas si aún no existen:

| Tabla | Contenido |
| --- | --- |
| `chunks_originales` | Fragmentos y metadatos de origen. |
| `chunks_embeddings` | Fragmentos con un vector válido de 768 dimensiones. |
| `intentos_embeddings` | Resultado y estadísticas de cada intento de generación. |

Después abre `sql/02_crear_modelo.sql`, sustituye `TU_PROYECTO` y ejecútalo. La conexión indicada en el archivo es `practica_vertex` en `europe-west1`, tal como la hemos creado. Revisa los detalles del modelo si ya existía: `IF NOT EXISTS` no cambia uno anterior.

> **Teoría — representación:** cada fila de la primera tabla es un chunk. Después, `embedding` será un `ARRAY<FLOAT64>`: una lista de coordenadas numéricas que representa el texto. Guardamos también el texto original porque los números por sí solos no son una respuesta legible.

## 5. Preparar los primeros chunks

En este paso eliges qué documentos preparar. Puedes seguir la opción A, la B o ambas. Antes de continuar con BigQuery, completa la preparación de los apartados 1 a 4. Los comandos se ejecutan desde `NoSql_day2/practica_cuenta_propia/practica_4`, con el entorno virtual activo:

```bash
source .venv/bin/activate
```

La preparación de chunks es local: todavía no sube documentos a BigQuery ni llama a Gemini.

### Opción A — Preparar los ejemplos incluidos

Los cuatro archivos de `datos/ejemplos/` contienen textos ficticios sobre Cloud Storage, BigQuery, Firestore y seguridad. Para procesarlos todos a la vez:

```bash
python scripts/preparar_pdf.py --ejemplos
```

La salida muestra cuántos fragmentos se han creado por documento y la ruta completa del archivo JSONL. Por ejemplo, verás una línea similar a esta:

```text
Total: ... chunks. Archivo JSONL: /.../practica_4/resultados/preparacion_.../chunks.jsonl
```

La ruta exacta cambia en cada ejecución. Cópiala para cargar ese archivo en el paso 6.

### Opción B — Preparar un PDF propio

1. Copia a `datos/documentos/` un PDF con texto seleccionable que tengas autorización para procesar.
2. Ejecuta el comando con el nombre real de tu archivo. Por ejemplo, para un archivo llamado `Vacaciones_empresa.pdf`:

   ```bash
   python scripts/preparar_pdf.py --pdf "datos/documentos/Vacaciones_empresa.pdf"
   ```

   Si el archivo tiene otro nombre, sustituye `Vacaciones_empresa.pdf`. Las comillas permiten utilizar nombres que contienen espacios.

3. La terminal mostrará el número de chunks y la ruta completa de un nuevo archivo `chunks.jsonl`. Copia esa ruta para utilizarla en el paso 6.
4. Abre el JSONL y comprueba que los fragmentos contienen texto legible y que el campo `pagina` corresponde al PDF.

Para preparar varios PDF en un solo JSONL, repite `--pdf`:

```bash
python scripts/preparar_pdf.py \
  --pdf "datos/documentos/primer_documento.pdf" \
  --pdf "datos/documentos/segundo_documento.pdf"
```

Si una página no tiene texto extraíble, el programa avisa y la omite. Un PDF escaneado normalmente necesita OCR antes de usarlo aquí. La práctica no implementa OCR.

### Comprobar y cargar el resultado

Tanto los ejemplos como los PDF generan un `chunks.jsonl` en una carpeta nueva dentro de `resultados/`; por defecto no se sobrescriben ejecuciones anteriores. En el siguiente paso, usa la **ruta exacta que haya impreso el comando elegido**:

```bash
python scripts/cargar_chunks.py --archivo 'PEGA_AQUI_LA_RUTA_A_CHUNKS.jsonl'
```

La carga incorpora los fragmentos a BigQuery. Después tendrás que generar los embeddings con `sql/03_generar_embeddings.sql` en el paso 7 y hacer preguntas con `sql/05_busqueda_semantica.sql` en el paso 8.

Abre el JSONL: cada línea contiene un objeto con `documento_id`, `documento`, `pagina`, `posicion`, `chunk_id` y `texto`. Para los `.txt` de ejemplo, `pagina` es `null`; en un PDF, las páginas empiezan en 1.

El tamaño por defecto es **100 palabras aproximadas** y el solapamiento, 20. Son valores pequeños para observar varios chunks en los textos cortos del laboratorio; no son tokens reales de Gemini. Puedes experimentar:

```bash
python scripts/preparar_pdf.py --ejemplos --tamano 80 --solapamiento 15
```

Una ruta de salida explícita también es posible; debe ser un archivo que no exista:

```bash
python scripts/preparar_pdf.py --ejemplos --salida resultados/mis_chunks.jsonl
```

> **Teoría — corpus y chunking:** el corpus es el conjunto de documentos sobre el que buscamos. Un chunk es un fragmento de un documento. El solapamiento repite una parte para conservar contexto en los límites, pero también puede generar resultados similares y más peticiones. La práctica divide por palabras y conserva la puntuación; Gemini tokeniza internamente el texto que recibe.

**Comprueba:** abre varios chunks. ¿De qué documento proceden? ¿Puedes encontrar texto que se repita entre dos chunks consecutivos?

## 6. Cargar chunks en BigQuery

Si todavía no cargaste el JSONL en el paso 5, sustituye la ruta por la que mostró el programa, tanto si preparaste ejemplos como si preparaste PDF:

```bash
python scripts/cargar_chunks.py --archivo 'PEGA_AQUI_LA_RUTA_A_CHUNKS.jsonl'
```

El programa valida el JSONL, crea una tabla temporal con un nombre único, carga en ella y usa `MERGE` para añadir a `chunks_originales` solo los `chunk_id` que aún no existen. Tras una carga correcta intenta eliminar **esa tabla temporal propia**. Si algo falla, muestra su nombre para que puedas revisarla.

Repetir la carga del mismo archivo no inserta los mismos IDs otra vez. Si modificas un documento o cambias el tamaño de los chunks, se crean IDs nuevos y los fragmentos anteriores permanecen: esto no es una sincronización de versiones ni elimina versiones antiguas. Ejecuta las cargas de forma secuencial, no simultánea.

Abre `sql/04_explorar_datos.sql`, sustituye `TU_PROYECTO` y ejecuta el primer bloque para ver los textos. También puedes ejecutar el bloque de cobertura: inicialmente todos estarán pendientes de embeddings.

> **Teoría — metadatos:** `documento`, `pagina` y `posicion` permiten volver a la fuente. `chunk_id` identifica el fragmento y evita volver a cargar exactamente el mismo. Los metadatos ayudan a verificar si una respuesta recuperada realmente contiene la información buscada.

## 7. Generar los embeddings de los documentos

Abre `sql/03_generar_embeddings.sql`, sustituye `TU_PROYECTO` y ejecuta el script completo. Cada ejecución procesa como máximo **100 chunks pendientes**. Para una colección mayor, revisa la cobertura con `sql/04_explorar_datos.sql` y vuelve a ejecutar el script hasta procesar todos los lotes.

Lee el código y localiza estas partes:

1. `pendientes` selecciona los chunks que todavía no tienen un vector guardado.
2. `AI.GENERATE_EMBEDDING` envía el contenido al modelo remoto con `RETRIEVAL_DOCUMENT` y pide 768 dimensiones.
3. `intentos_embeddings` registra el estado y las estadísticas de cada fila.
4. Se guardan en `chunks_embeddings` solo vectores válidos, de 768 dimensiones y sin truncado.

**Comprueba las tres consultas finales de `04_explorar_datos.sql`**: cobertura, dimensiones y diagnóstico. La consulta puede terminar correctamente aunque algunas filas fallen. Si un intento muestra un error, texto truncado o estadísticas insuficientes, el chunk no se inserta en la tabla de vectores. Por defecto, los fallidos se omiten en ejecuciones posteriores para no impedir que avancen otros documentos. Tras investigar y corregir el problema, cambia `reintentar_fallidos` a `TRUE` en `03_generar_embeddings.sql`. Cada nuevo intento puede generar costes.

Si un chunk se trunca, prepara de nuevo el documento con un tamaño menor, cárgalo y genera sus nuevos embeddings. Los fragmentos anteriores permanecen en las tablas para que puedas inspeccionarlos; el sistema no los sustituye automáticamente. Si no hay texto extraíble en un PDF, revisa el paso 9.

> **Teoría — embeddings de documentos:** `RETRIEVAL_DOCUMENT` comunica al modelo que cada texto forma parte del corpus. El vector es una representación del chunk completo, no una lista de palabras. Guardarlo evita volver a generar los embeddings del corpus para cada pregunta. El modelo y las dimensiones deben coincidir entre corpus y consultas.

## 8. Preguntar con SQL

Abre `sql/05_busqueda_semantica.sql`, sustituye `TU_PROYECTO` y edita el valor de `pregunta`:

```sql
DECLARE pregunta STRING DEFAULT '¿Dónde puedo guardar fotografías y archivos?';
```

Ejecuta **todo el script** en BigQuery. Verás hasta cinco resultados con `documento`, `pagina`, `posicion`, `texto`, distancia y similitud coseno. Para los textos incluidos, busca un fragmento de `01_almacenamiento.txt` entre los resultados y lee si realmente responde a la intención.

Prueba después:

```text
¿Cómo puedo analizar los ingresos de las ventas con SQL?
¿Cómo evito vender más artículos de los que tengo en inventario?
¿Qué identidad usa BigQuery para llamar a Vertex AI?
```

Cada ejecución genera **un nuevo embedding de la pregunta** y puede tener coste. Los documentos no se vuelven a vectorizar. El script comprueba que existe el corpus y que la petición de la pregunta ha devuelto un vector válido; si falla, muestra un error en vez de simular una búsqueda vacía.

> **Teoría — búsqueda semántica:** la pregunta usa `RETRIEVAL_QUERY` y los documentos `RETRIEVAL_DOCUMENT`. `VECTOR_SEARCH` compara el vector de la pregunta con los vectores guardados. Aquí se usa fuerza bruta para obtener los vecinos exactos del corpus pequeño. La **distancia coseno menor** indica vectores más cercanos; la similitud es `1 - distancia`. No es un porcentaje de certeza y el primer resultado no está garantizado como respuesta correcta.

**Relaciona con la práctica 2:** allí comparábamos dos frases y dibujábamos una matriz. Aquí comparamos la pregunta con todos los fragmentos y ordenamos los resultados.

## 9. Incorporar tu propio PDF

Si ya comenzaste con los ejemplos y ahora quieres añadir un PDF, sigue la **opción B del paso 5**. Usa la nueva ruta JSONL para repetir el paso 6; después vuelve a ejecutar el paso 7 y pregunta de nuevo en el paso 8. Los chunks nuevos se añaden al corpus, de modo que las búsquedas posteriores abarcarán los documentos anteriores y los nuevos.

El script extrae texto por página con `pypdf`. Una página sin texto extraíble se notifica y se omite; un PDF escaneado o hecho de imágenes normalmente necesita OCR, que esta práctica no implementa. La calidad y el orden del texto extraído también dependen del PDF. No se vectoriza un PDF entero como una sola unidad: se guardan fragmentos y su página para poder recuperar fuentes concretas.

## 10. Actividades de aprendizaje

1. Busca los cuatro documentos con el primer bloque de `04_explorar_datos.sql`. ¿Cuántos chunks se han creado para cada uno?
2. Cambia las palabras de una pregunta sin cambiar su intención. ¿Aparece el mismo documento entre los primeros resultados?
3. Pregunta por un tema que no esté en el corpus. El buscador siempre intentará devolver los más cercanos; ¿por qué eso no demuestra que contienen la respuesta?
4. Compara los fragmentos de una misma fuente. ¿El solapamiento hace que aparezcan resultados repetidos?
5. Calcula la relación entre la distancia y la similitud de un resultado. ¿Cuál de las dos se ordena de menor a mayor?
6. Prepara un PDF propio con otro tamaño de chunk. ¿Qué mejora y qué empeora en la legibilidad y el contexto?

Para desarrollar el ejercicio con menos guía, utiliza también [README_ALUMNOS.md](README_ALUMNOS.md).

## Errores habituales

- **Falta `GOOGLE_CLOUD_PROJECT`:** revisa `.env` en `practica_4` y recuerda que las variables exportadas tienen prioridad.
- **Faltan credenciales:** ejecuta `gcloud auth application-default login` con el usuario autorizado.
- **No existe `chunks_originales`:** crea primero el dataset y ejecuta `01_crear_tablas.sql` en el mismo proyecto y región que `.env`.
- **Permiso `aiplatform.endpoints.predict`:** revisa `roles/aiplatform.user` en la cuenta de servicio de la conexión, no solo en tu usuario.
- **Error de ubicación:** confirma que dataset, conexión y trabajo de consulta utilizan `europe-west1` y que `.env` o las variables de la terminal no conservan una región anterior.
- **`RESOURCE_EXHAUSTED` o fallo en algunas filas:** revisa `intentos_embeddings`, espera o consulta cuotas; después habilita `reintentar_fallidos` y procesa de nuevo. No supongas que una consulta terminada significa que todas las filas tuvieron éxito.
- **PDF sin texto:** usa un PDF con texto seleccionable o aplica OCR antes de preparar los chunks.
- **Resultados vacíos:** inspecciona cobertura y fallos; una pregunta sobre un tema ausente aun puede devolver los vecinos más cercanos, aunque no contengan la respuesta.

## Limpieza

Las tablas y el modelo permanecen en BigQuery hasta que se borren. Cuando hayas terminado y **solo si creaste el dataset aislado para esta práctica**, puedes eliminarlo desde la consola, comprobando antes que no contiene recursos o datos que debas conservar. Eliminar un dataset con sus contenidos borra sus tablas, embeddings y modelo de referencia. Elimina la conexión `practica_vertex` solo si también la creaste para esta práctica y no la usa nadie más. Los archivos `resultados/` y PDF locales son independientes y no se eliminan al borrar el dataset.

No hace falta deshabilitar APIs compartidas. Si un administrador concedió permisos solo para esta práctica, puede revisarlos y retirarlos al terminar.

## Referencias oficiales

- [Generar embeddings en BigQuery](https://docs.cloud.google.com/bigquery/docs/generate-text-embedding).
- [`AI.GENERATE_EMBEDDING`](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/bigqueryml-syntax-ai-generate-embedding).
- [Tipos de tarea para embeddings](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/embeddings/task-types).
- [`VECTOR_SEARCH` y distancia](https://docs.cloud.google.com/bigquery/docs/reference/standard-sql/search_functions).
- [Índices vectoriales y búsqueda por fuerza bruta](https://docs.cloud.google.com/bigquery/docs/vector-index).
