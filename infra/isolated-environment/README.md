# Eval infrastructure

This root manages the `onolys-eval` project only: eval backend and worker Cloud Run services, Cloud Tasks,
buckets, Firestore database, Hosting site, identity, secrets, IAM and the deployer identity. Product staging and
production are owned by `Onolys/onolys` and are not defined here; the root refuses any project other than `onolys-eval`.
The shared resources live in `../modules/environment`.
Examples are in `examples/`; state buckets and credentials are configured separately.

See [runtime settings and staged rollout](../../docs/implementation/isolated-environments.md).
No apply, database deletion or deployment is automatic from this source checkout.

CI runs formatting, validation and provider-mocked plan assertions. Use Terraform 1.9.8
and the committed provider lock file. Never use the product's state backend for eval.

## Plan and apply

Initialize the eval state backend with `backend-eval.hcl` and set up
`environment-eval.tfvars` using the files under `examples/`. Remove any `git_sha`
assignment from your operator tfvars. The `deploy-eval` workflow owns `GIT_SHA`
on both services. Before each plan or apply, `live-tfvars.py` reads it from
`onolys-eval-backend-eval` and writes the ignored `live.tfvars` file. The script
uses Application Default Credentials with Cloud Run read access and requires
`google-auth` and `requests`.

Run from the repository root.

```sh
terraform -chdir=infra/isolated-environment init -backend-config=backend-eval.hcl
python3 infra/scripts/live-tfvars.py && terraform -chdir=infra/isolated-environment plan \
  -var-file=environment-eval.tfvars -var-file=live.tfvars
python3 infra/scripts/live-tfvars.py && terraform -chdir=infra/isolated-environment apply \
  -var-file=environment-eval.tfvars -var-file=live.tfvars
```

If the Terraform `region` differs from `us-central1`, pass that region to the
script with `--region`. For initial provisioning before the backend service
exists, omit the script and `-var-file=live.tfvars` to use the Terraform default.

Terraform owns `llm_secrets`, a map from environment variable names to Secret
Manager base IDs. Seed secret values separately with `infra/scripts/seed-secrets.py`.
