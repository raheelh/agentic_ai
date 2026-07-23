# Savora ArgoCD manifests (optional GitOps path)

The primary CI/CD path in this repo is push-based:
`.github/workflows/deploy-staging.yml` / `deploy-production.yml` run `helm
upgrade` directly against the cluster after building and pushing images (see
[`deploy/helm/README.md`](../helm/README.md)).

If you'd rather run pull-based GitOps instead -- ArgoCD continuously
reconciling the cluster against this repo, with CI only responsible for
build/push/test -- apply the two `ApplicationSet` manifests here once:

```bash
kubectl apply -f applicationset-migration.yaml
kubectl apply -f applicationset-agents.yaml
```

This generates:

- One `Application` per environment for `savora-migration` (sync-wave `0`).
- One `Application` per (environment x service) cell -- 2 environments x 7
  services = 14 Applications -- for `savora-agent` (sync-wave `1`, so they
  always sync after migrations).

## What's still manual in this path

`image.repository` / `image.tag` and (for the four event-driven agents)
`autoscaling.keda.kafkaBootstrapServers` aren't set by the ApplicationSets
above -- they need either:

1. **Argo CD Image Updater**, watching each ECR repository and writing the
   resolved tag back as an annotation/parameter, or
2. A CI job that commits an updated `values-<service>.override.yaml` (image
   tag bump) to this repo, which ArgoCD then picks up on its next poll.

Either is a reasonable choice; this repo doesn't commit to one so it isn't
prescribing a GitOps tool opinion beyond "here are working ApplicationSets
if you want them." The push-based workflows in `.github/workflows` are
fully self-contained and don't depend on either.
