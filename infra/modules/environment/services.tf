# Cloud Run shells. The image is owned by CI after first create (ignore_changes).
# GIT_SHA is set by the deploy workflows on every deploy. Provider v6 models `env` as a SET, so a single entry
# cannot be ignored (env[0] is rejected) and ignoring all of env would also hide secret-ref changes. It is
# therefore a variable: pass the live value on plan/apply (git_sha).

locals {
  # "staging" is required: the product ENV allow-list is local/test/staging/prod. Eval routes and STT providers live in config/staging/; ENV carries the same value.
  runtime_env = "staging"
  worker_url  = "https://onolys-worker-eval-${data.google_project.this.number}.${var.region}.run.app"
  # Deterministic run.app URL (same pattern as worker_url); the backend verifies Cloud Tasks OIDC against it.
  eval_backend_url = "https://onolys-eval-backend-eval-${data.google_project.this.number}.${var.region}.run.app"
  routes_env = [
    { name = "ROUTES_FILE", value = "config/${local.runtime_env}/routes.yaml" },
    { name = "DEFAULT_PRESET", value = var.default_preset },
  ]
  # Both eval services run the same app. Every queued task targets the private worker.
  eval_runtime_env = [
    { name = "ENV", value = local.runtime_env },
    { name = "GCP_PROJECT", value = var.project },
    { name = "REGION", value = var.region },
    { name = "AUTH_PROJECT", value = var.auth_project },
    { name = "AUDIO_BUCKET", value = google_storage_bucket.audio.name },
    { name = "DATASETS_BUCKET", value = var.datasets_bucket },
    { name = "TASKS_QUEUE", value = google_cloud_tasks_queue.steps.name },
    { name = "TASKS_SA", value = google_service_account.tasks_invoker.email },
    { name = "WORKER_URL", value = local.worker_url },
    { name = "SERVICE_URL", value = local.eval_backend_url },
    { name = "TASKS_OIDC_AUDIENCE", value = local.worker_url },
    { name = "CORS_ORIGINS", value = join(",", var.cors_origins) },
    { name = "EVAL_MAX_PER_PROVIDER", value = tostring(var.eval_max_per_provider) },
  ]
}

resource "google_cloud_run_v2_service" "worker" {
  project             = var.project
  location            = var.region
  name                = "onolys-worker-eval"
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account                  = google_service_account.worker.email
    timeout                          = "900s"
    max_instance_request_concurrency = var.worker_concurrency

    scaling {
      min_instance_count = 0
      max_instance_count = var.worker_max_instances
    }

    containers {
      image = var.placeholder_image

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
        cpu_idle = true
      }

      env {
        name  = "GIT_SHA"
        value = var.git_sha
      }
      env {
        name = "UID_HMAC_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.uid_hmac.secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "EVAL_ALLOWED_EMAILS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.eval_allowed_emails.secret_id
            version = "latest"
          }
        }
      }
      dynamic "env" {
        for_each = local.eval_runtime_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
      dynamic "env" {
        for_each = local.routes_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
      dynamic "env" {
        for_each = local.worker_provider_secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.provider[env.key].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      template[0].revision,
      client,
      scaling, # service-level block the API fills with zeros (perpetual diff); per-revision scaling is set in template
      client_version,
      labels["commit-sha"], # set by CI (google-github-actions/deploy-cloudrun)
      labels["managed-by"], # set by CI
      template[0].labels["commit-sha"],
      template[0].labels["managed-by"],
      template[0].labels["goog-terraform-provisioned"],
    ]
  }

  depends_on = [
    google_secret_manager_secret_iam_member.hmac,
    google_secret_manager_secret_iam_member.eval_worker_allowed_emails,
    google_secret_manager_secret_iam_member.worker_provider,
  ]
}

resource "google_cloud_run_v2_service" "eval_backend" {
  project             = var.project
  location            = var.region
  name                = "onolys-eval-backend-eval"
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    # Same SA as the module's api (identical grants by construction).
    service_account                  = google_service_account.api.email
    timeout                          = "60s"
    max_instance_request_concurrency = 20

    scaling {
      min_instance_count = 0 # Cloud Tasks wakes it
      max_instance_count = var.api_max_instances
    }

    containers {
      image = var.placeholder_image

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle = true
      }

      env {
        name  = "GIT_SHA"
        value = var.git_sha
      }
      env {
        name = "UID_HMAC_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.uid_hmac.secret_id
            version = "latest"
          }
        }
      }
      env {
        name  = "BLOB_SIGNER_EMAIL"
        value = google_service_account.api.email
      }
      env {
        name = "EVAL_ALLOWED_EMAILS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.eval_allowed_emails.secret_id
            version = "latest"
          }
        }
      }
      dynamic "env" {
        for_each = local.eval_runtime_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
      dynamic "env" {
        for_each = local.routes_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      template[0].revision,
      client,
      scaling,
      client_version,
      labels["commit-sha"],
      labels["managed-by"],
      template[0].labels["commit-sha"],
      template[0].labels["managed-by"],
      template[0].labels["goog-terraform-provisioned"],
    ]
  }

  depends_on = [
    google_secret_manager_secret_iam_member.hmac,
    google_secret_manager_secret_iam_member.eval_allowed_emails,
  ]
}

# --- invokers ---
resource "google_cloud_run_v2_service_iam_member" "worker_tasks_invoker" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.worker.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.tasks_invoker.email}"
}

# Auth is in-app (Firebase ID token + allowlist).
resource "google_cloud_run_v2_service_iam_member" "eval_backend_public" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.eval_backend.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}
