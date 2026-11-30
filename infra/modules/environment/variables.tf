variable "project" {
  type = string
}

variable "region" {
  type = string
}

variable "database_id" {
  description = "Firestore database id."
  type        = string
}

variable "delete_protection" {
  description = "Firestore deletion protection; protected databases are abandoned on removal."
  type        = bool
  default     = false
}

variable "cors_origins" {
  description = "Browser origins allowed to PUT to the audio bucket via signed URLs and to call the eval backend (CORS_ORIGINS)."
  type        = list(string)
}

variable "worker_concurrency" {
  type = number
}

variable "worker_max_instances" {
  description = "Queue max_concurrent_dispatches = worker_concurrency x worker_max_instances."
  type        = number
}

variable "llm_secrets" {
  description = "Env-var name to BASE secret id for LLM provider keys; the module creates `<base>-eval`."
  type        = map(string)
}

variable "stt_secrets" {
  description = "Env-var name to BASE secret id for STT provider keys (worker only); the module creates `<base>-eval`."
  type        = map(string)
  default     = {}
}

variable "placeholder_image" {
  description = "Public image used until CI deploys the real one (image is ignored after create)."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "api_max_instances" {
  description = "Max instances of the eval backend service."
  type        = number
  default     = 3
}

variable "default_preset" {
  description = "Default preset name in the routes file."
  type        = string
  default     = "default"
}

variable "git_sha" {
  description = "Current GIT_SHA set by deploy-eval. Defaults to unset for initial provisioning."
  type        = string
  default     = "unset"
}

variable "datasets_bucket" {
  description = "Read-only dataset bucket for both eval services."
  type        = string
}

variable "eval_max_per_provider" {
  description = "MAX_PER_PROVIDER on both eval services: max interviews in parallel per AI provider (enforced by the backend scheduler, not Terraform)."
  type        = number
  default     = 2
}

variable "audio_bucket_name" {
  description = "Globally unique audio bucket name."
  type        = string
}

variable "auth_project" {
  description = "Firebase identity project for ID-token verification."
  type        = string
}

variable "speech_object_prefix" {
  description = "Audio-object prefix readable by the Speech service agent."
  type        = string
}
