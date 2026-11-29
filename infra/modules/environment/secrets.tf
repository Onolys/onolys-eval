# Secret shells only; values are written by infra/scripts/seed-secrets.py so they never enter state.
# Provider-key shells (llm_secrets/stt_secrets) are per environment: `<base>-eval`.

resource "google_secret_manager_secret" "uid_hmac" {
  project   = var.project
  secret_id = "uid-hmac-key-eval"

  replication {
    auto {}
  }
}

# Eval allowlist: shell only, value copied out of band / seed-secrets.py --allowlist.
resource "google_secret_manager_secret" "eval_allowed_emails" {
  project   = var.project
  secret_id = "eval-allowed-emails-eval"

  replication {
    auto {}
  }
}

# The eval-backend (api SA) reads only the HMAC key and the allowlist; provider keys stay worker-only.
resource "google_secret_manager_secret_iam_member" "eval_allowed_emails" {
  project   = var.project
  secret_id = google_secret_manager_secret.eval_allowed_emails.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"
}

# The private worker runs the same allowlisted app without any public invoker grant.
resource "google_secret_manager_secret_iam_member" "eval_worker_allowed_emails" {
  project   = var.project
  secret_id = google_secret_manager_secret.eval_allowed_emails.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.worker.email}"
}

locals {
  # Keys are the env-var names (known at plan time); values the BASE secret ids (`-eval` suffix added below).
  worker_provider_secrets = merge(var.llm_secrets, var.stt_secrets)
}

resource "google_secret_manager_secret" "provider" {
  for_each  = local.worker_provider_secrets
  project   = var.project
  secret_id = "${each.value}-eval"

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "hmac" {
  for_each  = local.runtime_sas
  project   = var.project
  secret_id = google_secret_manager_secret.uid_hmac.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value}"
}

resource "google_secret_manager_secret_iam_member" "worker_provider" {
  for_each  = local.worker_provider_secrets
  project   = var.project
  secret_id = google_secret_manager_secret.provider[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.worker.email}"
}
