# Isolated environment infrastructure

The root provisions isolated `onolys-eval` and the retained copied staging configuration.
Eval uses `(default)` Firestore; staging retains its `staging` database and runtime.
Examples are in `examples/`; state buckets and credentials are configured separately.

See [runtime settings and staged rollout](../../docs/implementation/isolated-environments.md).
No apply, database deletion or deployment is automatic from this source checkout.

CI runs formatting, validation and provider-mocked plan assertions. Use Terraform 1.9.8
and the committed provider lock file. Never use the product's state backend for eval.
