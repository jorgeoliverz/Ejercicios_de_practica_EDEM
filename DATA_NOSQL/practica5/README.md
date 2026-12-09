# Práctica 5 — Terraform: ingesta y RAG

```
PIPELINE 1 (ingesta)
  gcloud storage cp doc.pdf gs://BUCKET/raw/
        └─► Cloud Function → chunks → embeddings (Gemini) → BigQuery

PIPELINE 2 (respuesta fundamentada)
  POST {"pregunta": "..."} ─► Cloud Function
        └─► embedding → búsqueda coseno en BigQuery → ChatGPT o Gemini → respuesta + fuentes
```

## Desplegar

El ID del proyecto no está en el código: se define en `terraform.tfvars` (`project_id`).
Para los scripts de Python: `export GCP_PROJECT_ID=tu-proyecto`.

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # edita tu correo en rag_invokers
terraform init
terraform plan
terraform apply
```

## Usar

```bash
# Pipeline 1
gcloud storage cp mi_documento.pdf gs://TU_PROYECTO_GCP-datos-rag/raw/

# Pipeline 2 (el comando exacto sale en `terraform output preguntar`)
curl -s -X POST URL_RAG -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H "Content-Type: application/json" -d '{"pregunta": "...", "k": 4}'
```

## ChatGPT en lugar de Gemini

```bash
export TF_VAR_openai_api_key=sk-...
terraform apply -var llm_provider=openai
```

## Borrar todo

```bash
terraform destroy
```
