data "google_project" "this" {}

locals {
  apis = [
    "storage.googleapis.com",
    "bigquery.googleapis.com",
    "aiplatform.googleapis.com",
    "cloudfunctions.googleapis.com",
    "run.googleapis.com",
    "eventarc.googleapis.com",
    "pubsub.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
  ]
  use_openai = var.llm_provider == "openai"
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# ───────────────────────── Almacenamiento ─────────────────────────
# Bucket de datos: aquí se suben los PDF/TXT (carpeta raw/)
resource "google_storage_bucket" "datos" {
  name                        = "${var.project_id}-datos-rag"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = var.force_destroy
  depends_on                  = [google_project_service.apis]
}

# Bucket con el código de las funciones
resource "google_storage_bucket" "codigo" {
  name                        = "${var.project_id}-codigo-funciones"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
  depends_on                  = [google_project_service.apis]
}

# ───────────────────────── BigQuery ─────────────────────────
resource "google_bigquery_dataset" "rag" {
  dataset_id                 = var.dataset_id
  location                   = var.region
  delete_contents_on_destroy = var.force_destroy
  depends_on                 = [google_project_service.apis]
}

resource "google_bigquery_table" "chunks" {
  dataset_id          = google_bigquery_dataset.rag.dataset_id
  table_id            = var.table_id
  deletion_protection = false
  clustering          = ["documento"] # filtrar por documento escanea menos datos

  schema = jsonencode([
    { name = "chunk_id", type = "STRING", mode = "REQUIRED" },
    { name = "documento", type = "STRING", mode = "REQUIRED" },
    { name = "pagina", type = "INT64", mode = "NULLABLE" },
    { name = "chunk_text", type = "STRING", mode = "REQUIRED" },
    { name = "embedding", type = "FLOAT64", mode = "REPEATED" },
    { name = "creado_en", type = "TIMESTAMP", mode = "NULLABLE" },
  ])
}

# ───────────────────────── Identidades (mínimo privilegio) ─────────────────────────
resource "google_service_account" "ingesta" {
  account_id   = "sa-ingesta-rag"
  display_name = "Pipeline 1 - ingesta"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "rag" {
  account_id   = "sa-consulta-rag"
  display_name = "Pipeline 2 - RAG"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "ingesta" {
  for_each = toset([
    "roles/bigquery.jobUser",
    "roles/aiplatform.user",
    "roles/eventarc.eventReceiver",
    "roles/run.invoker",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.ingesta.email}"
}

resource "google_project_iam_member" "rag" {
  for_each = toset([
    "roles/bigquery.jobUser",
    "roles/aiplatform.user",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.rag.email}"
}

resource "google_storage_bucket_iam_member" "ingesta_lee_datos" {
  bucket = google_storage_bucket.datos.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.ingesta.email}"
}

resource "google_bigquery_table_iam_member" "ingesta_escribe" {
  dataset_id = google_bigquery_dataset.rag.dataset_id
  table_id   = google_bigquery_table.chunks.table_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.ingesta.email}"
}

resource "google_bigquery_table_iam_member" "rag_lee" {
  dataset_id = google_bigquery_dataset.rag.dataset_id
  table_id   = google_bigquery_table.chunks.table_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.rag.email}"
}

# Cloud Storage necesita publicar eventos en Pub/Sub para disparar la función
data "google_storage_project_service_account" "gcs" {}

resource "google_project_iam_member" "gcs_pubsub" {
  project = var.project_id
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${data.google_storage_project_service_account.gcs.email_address}"
}

# Cloud Build (compilación de las funciones gen2) usa la cuenta por defecto de Compute
resource "google_project_iam_member" "build" {
  project = var.project_id
  role    = "roles/cloudbuild.builds.builder"
  member  = "serviceAccount:${data.google_project.this.number}-compute@developer.gserviceaccount.com"
}

# ───────────────────────── Código de las funciones ─────────────────────────
data "archive_file" "ingesta" {
  type        = "zip"
  source_dir  = "${path.module}/../functions/ingesta"
  output_path = "${path.module}/.build/ingesta.zip"
}

data "archive_file" "rag" {
  type        = "zip"
  source_dir  = "${path.module}/../functions/rag"
  output_path = "${path.module}/.build/rag.zip"
}

resource "google_storage_bucket_object" "ingesta" {
  name   = "ingesta-${data.archive_file.ingesta.output_md5}.zip"
  bucket = google_storage_bucket.codigo.name
  source = data.archive_file.ingesta.output_path
}

resource "google_storage_bucket_object" "rag" {
  name   = "rag-${data.archive_file.rag.output_md5}.zip"
  bucket = google_storage_bucket.codigo.name
  source = data.archive_file.rag.output_path
}

# ═════════════════ PIPELINE 1: subida a Cloud Storage -> chunks -> embeddings -> BigQuery ═════════════════
resource "google_cloudfunctions2_function" "ingesta" {
  name     = "pipeline-ingesta"
  location = var.region

  build_config {
    runtime     = "python312"
    entry_point = "ingesta"
    source {
      storage_source {
        bucket = google_storage_bucket.codigo.name
        object = google_storage_bucket_object.ingesta.name
      }
    }
  }

  service_config {
    available_memory      = "512Mi"
    timeout_seconds       = 540
    max_instance_count    = 3
    service_account_email = google_service_account.ingesta.email
    environment_variables = {
      PROJECT_ID           = var.project_id
      DATASET              = google_bigquery_dataset.rag.dataset_id
      TABLE                = google_bigquery_table.chunks.table_id
      BQ_LOCATION          = var.region
      EMBEDDING_MODEL      = var.embedding_model
      EMBEDDING_DIMENSIONS = tostring(var.embedding_dimensions)
      EMBEDDING_LOCATION   = var.region
    }
  }

  event_trigger {
    trigger_region        = var.region
    event_type            = "google.cloud.storage.object.v1.finalized"
    retry_policy          = "RETRY_POLICY_DO_NOT_RETRY"
    service_account_email = google_service_account.ingesta.email
    event_filters {
      attribute = "bucket"
      value     = google_storage_bucket.datos.name
    }
  }

  depends_on = [
    google_project_iam_member.gcs_pubsub,
    google_project_iam_member.build,
    google_project_iam_member.ingesta,
    google_storage_bucket_iam_member.ingesta_lee_datos,
    google_bigquery_table_iam_member.ingesta_escribe,
  ]
}

# ═════════════════ PIPELINE 2: pregunta -> búsqueda en BigQuery -> ChatGPT/Gemini -> respuesta fundamentada ═════════════════
resource "google_secret_manager_secret" "openai" {
  count     = local.use_openai ? 1 : 0
  secret_id = "openai-api-key"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "openai" {
  count       = local.use_openai ? 1 : 0
  secret      = google_secret_manager_secret.openai[0].id
  secret_data = var.openai_api_key
}

resource "google_secret_manager_secret_iam_member" "rag_lee_clave" {
  count     = local.use_openai ? 1 : 0
  secret_id = google_secret_manager_secret.openai[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.rag.email}"
}

resource "google_cloudfunctions2_function" "rag" {
  name     = "pipeline-rag"
  location = var.region

  build_config {
    runtime     = "python312"
    entry_point = "rag"
    source {
      storage_source {
        bucket = google_storage_bucket.codigo.name
        object = google_storage_bucket_object.rag.name
      }
    }
  }

  service_config {
    available_memory      = "512Mi"
    timeout_seconds       = 120
    max_instance_count    = 3
    service_account_email = google_service_account.rag.email
    environment_variables = {
      PROJECT_ID           = var.project_id
      DATASET              = google_bigquery_dataset.rag.dataset_id
      TABLE                = google_bigquery_table.chunks.table_id
      BQ_LOCATION          = var.region
      EMBEDDING_MODEL      = var.embedding_model
      EMBEDDING_DIMENSIONS = tostring(var.embedding_dimensions)
      EMBEDDING_LOCATION   = var.region
      LLM_PROVIDER         = var.llm_provider
      GEMINI_MODEL         = var.gemini_model
      GEMINI_LOCATION      = "global"
      OPENAI_MODEL         = var.openai_model
      MAX_BYTES_BILLED     = tostring(var.max_bytes_billed)
    }

    dynamic "secret_environment_variables" {
      for_each = local.use_openai ? [1] : []
      content {
        key        = "OPENAI_API_KEY"
        project_id = var.project_id
        secret     = google_secret_manager_secret.openai[0].secret_id
        version    = "latest"
      }
    }
  }

  depends_on = [
    google_project_iam_member.build,
    google_project_iam_member.rag,
    google_bigquery_table_iam_member.rag_lee,
    google_secret_manager_secret_version.openai,
    google_secret_manager_secret_iam_member.rag_lee_clave,
  ]
}

# El endpoint NO es público: solo lo llaman los miembros indicados
resource "google_cloud_run_v2_service_iam_member" "rag_invokers" {
  for_each = toset(var.rag_invokers)
  project  = var.project_id
  location = var.region
  name     = google_cloudfunctions2_function.rag.name
  role     = "roles/run.invoker"
  member   = each.value
}
