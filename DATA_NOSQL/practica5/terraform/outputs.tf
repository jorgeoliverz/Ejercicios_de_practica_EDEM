output "bucket_datos" {
  value = google_storage_bucket.datos.name
}

output "subir_documento" {
  description = "Pipeline 1: sube un archivo y se procesa solo."
  value       = "gcloud storage cp MI_DOCUMENTO.pdf gs://${google_storage_bucket.datos.name}/raw/"
}

output "rag_url" {
  value = google_cloudfunctions2_function.rag.service_config[0].uri
}

output "preguntar" {
  description = "Pipeline 2: pregunta con tu identidad de gcloud."
  value       = <<-EOT
    curl -s -X POST ${google_cloudfunctions2_function.rag.service_config[0].uri} \
      -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
      -H "Content-Type: application/json" \
      -d '{"pregunta": "¿Qué dice el documento sobre ...?", "k": 4}'
  EOT
}

output "tabla_bigquery" {
  value = "${var.project_id}.${google_bigquery_dataset.rag.dataset_id}.${google_bigquery_table.chunks.table_id}"
}
