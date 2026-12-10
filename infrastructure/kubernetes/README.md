# Optional Kubernetes Deployment

Docker Compose (`docker-compose.yml` at repo root) is the primary deployment target.
These Kubernetes manifests are provided as an optional production-style deployment layout.

## Apply Order

1. Replace placeholder secrets in `configmap.yaml` (never commit real secrets).
2. Build and push `opsmind-backend:latest` and `opsmind-frontend:latest` to your registry.
3. Apply manifests:
   ```bash
   kubectl apply -f infrastructure/kubernetes/namespace.yaml
   kubectl apply -f infrastructure/kubernetes/configmap.yaml
   kubectl apply -f infrastructure/kubernetes/postgres.yaml
   kubectl apply -f infrastructure/kubernetes/data-services.yaml
   kubectl apply -f infrastructure/kubernetes/backend-and-workers.yaml
   kubectl apply -f infrastructure/kubernetes/frontend-and-ingress.yaml
   ```

## Scaling Notes

- `opsmind-ml-worker` stays at `replicas: 1` (or partitioned by `server_id` hash) because sliding-window state is per server.
- `opsmind-ai-worker` and `opsmind-backend` scale horizontally behind Redis pub/sub and PostgreSQL.
