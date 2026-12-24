# ML Platform Lab

A local, containerized MLOps infrastructure built to learn and demonstrate production-oriented ML platform engineering.

The project currently provides centralized experiment tracking, metadata storage, and S3-compatible artifact storage. Future milestones will add Airflow orchestration, Kubernetes workloads, model training pipelines, and model serving.

## 1. Current Architecture

```text
                    Developer / ML Engineer
                              |
                              |
                       MLflow Client
                              |
                              v
                     +----------------+
                     |  MLflow Server |
                     |   Port: 5000   |
                     +----------------+
                        /          \
                       /            \
                      v              v
             +-------------+   +-------------+
             | PostgreSQL  |   |   RustFS    |
             | Metadata DB |   | Object Store|
             | Port: 5433  |   | Port: 9000  |
             +-------------+   +-------------+
                                      |
                                      v
                                S3 Buckets
```

### Infrastructure Components

| Component | Technology | Docker Image |
|---|---|---|
| Metadata database | PostgreSQL 17 | `postgres:17` |
| Experiment tracking | MLflow 3.19.0 | Custom image |
| Object storage | RustFS 1.1.0 | `rustfs/rustfs:1.1.0` |
| Container orchestration | Docker Compose | Docker Compose |

### How the components work together

1. An ML engineer connects to the MLflow tracking server.
2. MLflow stores experiment metadata, parameters, metrics, and run information in PostgreSQL.
3. MLflow stores artifacts through its artifact-serving endpoint.
4. RustFS stores the actual artifact objects using its S3-compatible API.
5. Docker named volumes provide persistent storage for PostgreSQL and RustFS.

## 2. Project Structure

```text
mlops-platform/
│
├── infrastructure/
│   └── docker-compose.yml
│
├── mlflow/
│   └── Dockerfile
│
├── scripts/
│   └── tests/
│       └── test_mlflow_storage.py
│
├── backups/
│   ├── postgres/
│   └── rustfs/
│
├── docs/
│
├── .env
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

> The `.venv`, `.git`, and local backup files are not intended to be committed to GitHub.

## 3. Service Endpoints

All endpoints below are for accessing the services from the Windows host.

| Service | Endpoint | Purpose |
|---|---|---|
| MLflow UI | http://localhost:5000 | Experiments and model tracking |
| MLflow health | http://localhost:5000/health | Health check |
| RustFS Console | http://localhost:9001 | Bucket and object management |
| RustFS S3 API | http://localhost:9000 | S3-compatible object API |
| PostgreSQL | `localhost:5433` | Database connection |

### Internal Docker networking

Containers communicate using Docker service names, not `localhost`.

| Service | Internal address |
|---|---|
| PostgreSQL | `postgres:5432` |
| RustFS | `rustfs:9000` |
| MLflow | `mlflow:5000` |

Docker network:

```text
infrastructure_default
```

MLflow's artifact endpoint is accessed through the MLflow server. Client applications should generally use:

```text
http://localhost:5000
```

## 4. RustFS Bucket Configuration

Three buckets have been created in RustFS.

| Bucket | Intended purpose | Current status |
|---|---|---|
| `mlflow-artifacts` | MLflow artifacts, model files, evaluation outputs | Active |
| `mlops-datasets` | Future dataset storage | Created, currently empty |
| `model-checkpoints` | Future training checkpoints | Created, currently empty |

### Current MLflow artifact configuration

In `.env`:

```dotenv
MLFLOW_S3_ENDPOINT_URL=http://rustfs:9000
MLFLOW_ARTIFACTS_DESTINATION=s3://mlflow-artifacts
```

MLflow uses the artifact-serving endpoint to write and retrieve artifacts from RustFS.

The other two buckets are reserved for future integrations.

## 5. Environment Configuration

The `.env` file contains the actual local configuration and credentials.

**Never commit `.env` to GitHub.**

Use `.env.example` as the template for new installations.

Current configuration variables:

```dotenv
# PostgreSQL
POSTGRES_USER=mlops_admin
POSTGRES_PASSWORD=your_password
POSTGRES_DB=mlflow_db
POSTGRES_PORT=5433

# RustFS
RUSTFS_ACCESS_KEY=your_access_key
RUSTFS_SECRET_KEY=your_secret_key
RUSTFS_API_PORT=9000
RUSTFS_CONSOLE_PORT=9001

# MLflow
MLFLOW_VERSION=v3.19.0
MLFLOW_PORT=5000

# S3-compatible storage
AWS_DEFAULT_REGION=us-east-1
MLFLOW_S3_ENDPOINT_URL=http://rustfs:9000
MLFLOW_ARTIFACTS_DESTINATION=s3://mlflow-artifacts
```

The values above are illustrative placeholders. Use the actual values in your local `.env`.

## 6. Starting the Infrastructure

Run these commands from the project root:

```powershell
# Activate Python environment
.\.venv\Scripts\Activate.ps1

# Validate Compose configuration
docker compose --env-file .env -f infrastructure/docker-compose.yml config --quiet

# Start infrastructure
docker compose --env-file .env -f infrastructure/docker-compose.yml up -d --build

# Check service status
docker compose --env-file .env -f infrastructure/docker-compose.yml ps
```

Expected services:

```text
mlops-postgres
mlops-rustfs
mlops-mlflow
```

All three should reach `healthy` status.

## 7. Stopping the Infrastructure

Stop containers:

```powershell
docker compose --env-file .env -f infrastructure/docker-compose.yml down
```

This removes the Compose containers and network but preserves named volumes.

Start them again:

```powershell
docker compose --env-file .env -f infrastructure/docker-compose.yml up -d
```

### Important: Persistent Volumes

The following Docker volumes store persistent application data:

| Volume | Stores |
|---|---|
| `infrastructure_postgres_data` | PostgreSQL database files |
| `infrastructure_rustfs_data` | RustFS object data |

Check volumes:

```powershell
docker volume ls
```

**Warning:** Never use `docker compose down -v` unless you intentionally want to remove the associated volumes and their persistent data.

## 8. Health Checks

### Check running containers

```powershell
docker compose --env-file .env -f infrastructure/docker-compose.yml ps
```

### Check MLflow health

```powershell
Invoke-RestMethod http://localhost:5000/health
```

Expected response:

```text
OK
```

### Check container logs

```powershell
docker compose --env-file .env -f infrastructure/docker-compose.yml logs --tail 50
```

Individual services:

```powershell
docker logs --tail 50 mlops-postgres
docker logs --tail 50 mlops-rustfs
docker logs --tail 50 mlops-mlflow
```

## 9. MLflow Integration Test

Integration test location:

```text
scripts/tests/test_mlflow_storage.py
```

Run:

```powershell
python .\scripts\tests\test_mlflow_storage.py
```

The test verifies:

- Experiment creation or retrieval.
- Parameter logging.
- Metric logging.
- Artifact upload.
- Artifact download.
- Artifact content verification.
- Metadata retrieval.

Expected output:

```text
PASS: Experiment metadata verified.
PASS: Parameters and metrics verified.
PASS: Artifact upload and download verified.

All MLflow infrastructure integration checks passed!
```

MLflow UI:

http://localhost:5000

Experiment used by the integration test:

```text
infrastructure-validation
```

## 10. Backup Strategy

Local backups are stored under:

```text
backups/
├── postgres/
│   └── mlflow_db_YYYYMMDD_HHMMSS.dump
│
└── rustfs/
    ├── mlflow-artifacts/
    ├── mlops-datasets/
    └── model-checkpoints/
```

### PostgreSQL backup

A custom-format PostgreSQL dump was created using:

```powershell
$backupName = "mlflow_db_$(Get-Date -Format 'yyyyMMdd_HHmmss').dump"

docker exec mlops-postgres pg_dump `
    -U mlops_admin `
    -d mlflow_db `
    -Fc `
    -f "/tmp/$backupName"

docker cp "mlops-postgres:/tmp/$backupName" ".\backups\postgres\$backupName"
```

Inspect the backup archive:

```powershell
docker cp ".\backups\postgres\$backupName" "mlops-postgres:/tmp/$backupName"

docker exec mlops-postgres pg_restore --list "/tmp/$backupName"

docker exec mlops-postgres rm "/tmp/$backupName"
```

Note: Archive listing confirms readability, but a separate restore test is still required.

### RustFS object backup

RustFS supports an S3-compatible API.

We used the AWS CLI Docker image as a temporary client:

```text
public.ecr.aws/aws-cli/aws-cli:latest
```

Docker network:

```text
infrastructure_default
```

Endpoint:

```text
http://rustfs:9000
```

The bucket objects were copied using:

```powershell
aws s3 sync s3://BUCKET_NAME LOCAL_BACKUP_DIRECTORY
```

The command was executed inside the temporary AWS CLI container with credentials passed from `.env`.

The current local backup contains:

| Bucket | Objects |
|---|---:|
| `mlflow-artifacts` | 3 |
| `mlops-datasets` | 0 |
| `model-checkpoints` | 0 |

Total backed-up object size: 138 bytes.

These are current object-content backups. They do not constitute a full RustFS system recovery backup or preserve every possible bucket setting and object version.

## 11. Security and GitHub Guidelines

Before pushing this project to GitHub:

- Never commit `.env`.
- Never commit credentials or access keys.
- Never commit database backups.
- Never commit datasets, model weights, or generated artifacts.
- Keep Docker volumes outside Git.
- Use `.env.example` with placeholders.
- Pin infrastructure and Python dependency versions.
- Document setup and teardown commands.

Check ignored files:

```powershell
git status --short
git check-ignore .env
git check-ignore .\backups\postgres\mlflow_db_20261223_235056.dump
```

## 12. Current Project Status

### Completed

- [x] Docker and Docker Compose setup.
- [x] PostgreSQL container and persistent storage.
- [x] RustFS object storage.
- [x] MLflow tracking server.
- [x] PostgreSQL backend store integration.
- [x] RustFS S3-compatible artifact integration.
- [x] Three RustFS buckets created.
- [x] Health checks and service dependencies.
- [x] MLflow integration testing.
- [x] Persistence testing across container recreation.
- [x] PostgreSQL backup archive created and inspected.
- [x] RustFS object backup created and compared.

### Pending

- [ ] PostgreSQL restore drill.
- [ ] RustFS recovery drill.
- [ ] Airflow integration.
- [ ] Kubernetes deployment.
- [ ] Containerized model training workloads.
- [ ] Model registry workflow.
- [ ] Model inference service.
- [ ] Monitoring and observability.

## 13. Roadmap

The planned end-to-end ML platform workflow:

```text
             Dataset Management
                     |
                     v
              Airflow Scheduler
                     |
                     v
              ML Training Job
                     |
                     v
              MLflow Tracking
                 /       \
                v         v
           PostgreSQL   RustFS
                |
                v
           Model Registry
                |
                v
          Kubernetes Deployment
                |
                v
           Model Inference API
```

### Long-term objective

Build a production-oriented, self-hosted ML platform where data scientists can:

1. Manage datasets.
2. Submit training jobs.
3. Track experiments.
4. Register trained models.
5. Promote model versions.
6. Deploy models.
7. Monitor model performance.

---

**Project status:** Local MLflow infrastructure foundation completed. Next milestone: Airflow orchestration and Kubernetes integration.