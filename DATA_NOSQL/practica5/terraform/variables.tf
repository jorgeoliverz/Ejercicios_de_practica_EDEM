variable "project_id" {
  description = "ID del proyecto de Google Cloud."
  type        = string
}

variable "region" {
  description = "Región de Cloud Storage, BigQuery y las funciones (misma que practica4)."
  type        = string
  default     = "europe-west1"
}

variable "dataset_id" {
  type    = string
  default = "practica_embeddings"
}

variable "table_id" {
  type    = string
  default = "chunks_embeddings"
}

variable "embedding_model" {
  type    = string
  default = "gemini-embedding-001"
}

variable "embedding_dimensions" {
  type    = number
  default = 768
}

# ── Pipeline 2: LLM que redacta la respuesta ──
variable "llm_provider" {
  description = "'gemini' (Vertex AI, sin claves) u 'openai' (ChatGPT, requiere openai_api_key)."
  type        = string
  default     = "gemini"

  validation {
    condition     = contains(["gemini", "openai"], var.llm_provider)
    error_message = "llm_provider debe ser 'gemini' u 'openai'."
  }
}

variable "gemini_model" {
  type    = string
  default = "gemini-3-flash-preview"
}

variable "openai_model" {
  type    = string
  default = "gpt-4o-mini"
}

variable "openai_api_key" {
  description = "Solo si llm_provider = openai. Se guarda en Secret Manager (y queda en el state de Terraform)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "max_bytes_billed" {
  description = "Tope de bytes facturables por consulta de BigQuery (BigQuery cobra mínimo 10 MiB)."
  type        = number
  default     = 10485760
}

variable "rag_invokers" {
  description = "Quién puede llamar al endpoint RAG, p. ej. [\"user:tu@correo.com\"]. Vacío = nadie extra (no es público)."
  type        = list(string)
  default     = []
}

variable "force_destroy" {
  description = "Permite que terraform destroy borre bucket y dataset aunque tengan datos (entorno de prácticas)."
  type        = bool
  default     = true
}
