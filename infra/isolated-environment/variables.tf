variable "project" {
  description = "Existing, separately billed GCP project for eval."
  type        = string
  validation {
    condition     = var.project == "onolys-eval"
    error_message = "This root manages the eval environment only: project must be onolys-eval. Never point it at the product projects."
  }
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "hosting_site_id" {
  description = "New globally unique Firebase Hosting site; the eval custom domain is managed in identity.tf."
  type        = string
}

variable "audio_bucket_name" {
  description = "Globally unique bucket override; null uses PROJECT-audio."
  type        = string
  default     = null
}

variable "auth_project" {
  description = "Firebase token issuer project; null uses this runtime project (eval signs in through its own project)."
  type        = string
  default     = null
}

variable "manage_identity" {
  description = "Create this project's Identity Platform config (email/password) and Firebase web app. Eval sets it true; never manages an external auth project."
  type        = bool
  default     = false
  validation {
    condition     = !var.manage_identity || coalesce(var.auth_project, var.project) == var.project
    error_message = "Identity management is allowed only when auth_project equals this runtime project."
  }
}

variable "datasets_source_bucket" {
  description = "External read-only eval dataset source; empty creates a new project-owned dataset bucket. External IAM and content migration are separate owner operations."
  type        = string
  default     = ""
}

variable "datasets_bucket_name" {
  description = "Globally unique new eval dataset bucket override; null uses PROJECT-datasets."
  type        = string
  default     = null
}

variable "llm_secrets" {
  description = "Env name to base secret id; import pre-created shells, seed values outside Terraform."
  type        = map(string)
  default = {
    GEMINI_API_KEY    = "gemini-api-key"
    ANTHROPIC_API_KEY = "anthropic-api-key"
    OPENAI_API_KEY    = "openai-api-key"
    TYPESAFE_API_KEY  = "typesafe-api-key"
  }
}

variable "stt_secrets" {
  type    = map(string)
  default = {}
}

variable "git_sha" {
  description = "Live GIT_SHA from live.tfvars. Defaults to unset for initial provisioning."
  type        = string
  default     = "unset"
}

variable "placeholder_image" {
  description = "Bootstrap image; application images and deployment are a separate rollout."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "github_repository" {
  type    = string
  default = "Onolys/onolys-eval"
}
