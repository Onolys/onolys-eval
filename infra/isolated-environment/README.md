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
