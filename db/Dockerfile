# Migration runner image: applies Alembic migrations as a Kubernetes Job
# before a new version of any service is rolled out (see
# deploy/helm/savora-agent/templates/migration-job.yaml and the
# `pre-install,pre-upgrade` Helm hook that runs it ahead of the Argo Rollout).
FROM python:3.14-slim

WORKDIR /app
COPY db/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY db/alembic.ini ./alembic.ini
COPY db/migrations ./migrations

ENTRYPOINT ["alembic"]
CMD ["upgrade", "head"]
