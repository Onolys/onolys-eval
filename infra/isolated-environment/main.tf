locals {
  auth_project = coalesce(var.auth_project, var.project)
  site_origin  = "https://${var.hosting_site_id}.web.app"
  # Eval is also served from its custom domain, so the browser origin https://eval.onolys.com must pass CORS.
  eval_cors_origins = [local.site_origin, "https://${local.eval_custom_domain}", "http://localhost:5173"]
  apis = toset([
    "serviceusage.googleapis.com", "cloudresourcemanager.googleapis.com", "iam.googleapis.com",
    "iamcredentials.googleapis.com", "sts.googleapis.com", "run.googleapis.com",
    "artifactregistry.googleapis.com", "firestore.googleapis.com",
    "cloudtasks.googleapis.com", "cloudscheduler.googleapis.com", "secretmanager.googleapis.com",
    "identitytoolkit.googleapis.com", "firebase.googleapis.com", "firebasehosting.googleapis.com",
    "generativelanguage.googleapis.com",
    "firebaserules.googleapis.com", "speech.googleapis.com",
    "logging.googleapis.com", "monitoring.googleapis.com",
  ])
}

# Reusing an initialized state for another project/environment requires replacing this
# protected identity, so a mixed-up backend fails the plan rather than moving resources.
resource "terraform_data" "state_identity" {
  input            = { project = var.project, environment = "eval" }
  triggers_replace = [var.project, "eval"]
  lifecycle {
    prevent_destroy = true
  }
}

resource "google_project_service" "api" {
  for_each           = local.apis
  project            = var.project
  service            = each.value
  disable_on_destroy = false
}

resource "google_firebase_project" "this" {
  provider   = google-beta
  project    = var.project
  depends_on = [google_project_service.api]
}

resource "google_artifact_registry_repository" "onolys" {
  project       = var.project
  location      = var.region
  repository_id = "onolys"
  format        = "DOCKER"
  description   = "Onolys eval images"
  depends_on    = [google_project_service.api]
}

resource "google_firebase_hosting_site" "this" {
  provider   = google-beta
  project    = var.project
  site_id    = var.hosting_site_id
  depends_on = [google_firebase_project.this]
}

resource "google_storage_bucket" "datasets" {
  count                       = var.datasets_source_bucket == "" ? 1 : 0
  project                     = var.project
  name                        = coalesce(var.datasets_bucket_name, "${var.project}-datasets")
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  depends_on                  = [google_project_service.api]
}

locals {
  datasets_bucket = var.datasets_source_bucket != "" ? var.datasets_source_bucket : google_storage_bucket.datasets[0].name
}

module "environment" {
  source = "../modules/environment"

  project               = var.project
  region                = var.region
  database_id           = "(default)"
  delete_protection     = true
  audio_bucket_name     = coalesce(var.audio_bucket_name, "${var.project}-audio")
  auth_project          = local.auth_project
  speech_object_prefix  = "eval-uploads/"
  cors_origins          = local.eval_cors_origins
  worker_concurrency    = 2
  worker_max_instances  = 4
  llm_secrets           = var.llm_secrets
  stt_secrets           = var.stt_secrets
  git_sha               = var.git_sha
  placeholder_image     = var.placeholder_image
  datasets_bucket       = local.datasets_bucket
  eval_max_per_provider = 2

  depends_on = [google_project_service.api, terraform_data.state_identity]
}

resource "google_storage_bucket_iam_member" "datasets_reader" {
  count  = var.datasets_source_bucket == "" ? 1 : 0
  bucket = google_storage_bucket.datasets[0].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${module.environment.api_sa_email}"
}

# The eval worker loads the same pinned datasets as the backend.
resource "google_storage_bucket_iam_member" "datasets_worker_reader" {
  count  = var.datasets_source_bucket == "" ? 1 : 0
  bucket = google_storage_bucket.datasets[0].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${module.environment.worker_sa_email}"
}
