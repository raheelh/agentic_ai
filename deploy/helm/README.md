# Savora Helm charts

Two charts:

- **`savora-agent`** -- generic chart for the seven microservices (see the
  seven `values-<service>.yaml` files). Uses Argo Rollouts' `Rollout` kind
  instead of a plain `Deployment` so every deploy goes through a blue/green
  promotion instead of an in-place rolling update.
- **`savora-migration`** -- runs `db/migrations` (Alembic) as a Kubernetes
  Job ahead of the agent Rollouts.

## Cluster prerequisites

These are platform-level Helm releases installed once per cluster, outside
this repo's app-level charts (a real setup usually keeps them in a separate
"platform" repo/pipeline; commands here for completeness):

```bash
# Argo Rollouts controller + kubectl plugin
kubectl create namespace argo-rollouts
helm install argo-rollouts argo/argo-rollouts -n argo-rollouts

# KEDA (event-driven autoscaling on Kafka consumer lag)
helm install keda kedacore/keda -n keda --create-namespace

# External Secrets Operator (pulls from AWS Secrets Manager)
helm install external-secrets external-secrets/external-secrets -n external-secrets --create-namespace

# AWS Load Balancer Controller (for the api-gateway Ingress/ALB)
helm install aws-load-balancer-controller eks/aws-load-balancer-controller -n kube-system

# kube-prometheus-stack (Prometheus + the ServiceMonitor CRD the charts use)
helm install prometheus prometheus-community/kube-prometheus-stack -n monitoring --create-namespace
```

A `ClusterSecretStore` named `savora-secretstore` (referenced by every
`values-*.yaml`'s `externalSecrets.secretStoreName`) must point at the AWS
Secrets Manager entries `infra/terraform/modules/secrets` creates -- see
that module's README section for the IRSA role External Secrets needs.

## Deploying one service by hand

```bash
helm upgrade --install orchestrator-agent deploy/helm/savora-agent \
  -n savora-staging --create-namespace \
  -f deploy/helm/savora-agent/values-orchestrator-agent.yaml \
  --set image.repository=$ECR_REPO_URL \
  --set image.tag=$IMAGE_TAG \
  --set externalSecrets.secretsPrefix=savora/staging
```

`.github/workflows/deploy-staging.yml` / `deploy-production.yml` do exactly
this, once per service, with values coming from the build job and Terraform
outputs. See [`deploy/argocd/README.md`](../argocd/README.md) for the
alternative GitOps (pull-based) path using these same charts.

## Blue/green flow in one picture

```mermaid
sequenceDiagram
    participant CI as GitHub Actions
    participant K8s as EKS / Argo Rollouts
    participant Prom as Prometheus

    CI->>K8s: helm upgrade (new image tag)
    K8s->>K8s: scale up "green" ReplicaSet (preview)
    K8s->>Prom: prePromotionAnalysis queries (error rate, p99 latency)
    Prom-->>K8s: metrics within bounds
    K8s->>K8s: staging: auto-promote / production: wait for gate
    CI->>K8s: kubectl argo rollouts promote (production only)
    K8s->>K8s: flip activeService selector to "green"
    K8s->>Prom: postPromotionAnalysis queries
    Prom-->>K8s: metrics within bounds -> scale down "blue" after scaleDownDelaySeconds
    Note over K8s: any analysis failure at either stage auto-aborts,<br/>traffic stays on/returns to "blue"
```
