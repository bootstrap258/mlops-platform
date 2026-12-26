# MLOps Platform — Backend

Shared FastAPI backend for the MLOps Platform.

The backend provides REST APIs, database persistence, and object-storage integration for platform services. Business logic is organized into reusable modules under the shared application backend.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend development |
| FastAPI 0.135 | REST API framework |
| Uvicorn 0.41 | ASGI server |
| SQLAlchemy 2.0 | ORM and database access |
| asyncpg | Asynchronous PostgreSQL driver |
| Pydantic Settings | Configuration management |
| boto3 | S3-compatible object storage integration |
| RustFS | Video and artifact object storage |
| PostgreSQL 17 | Persistent application state |

## Project Structure

```text
application/backend/
├── requirements.txt
└── server/
    └── app/
        ├── api/
        │   └── health.py
        ├── core/
        │   ├── config.py
        │   ├── database.py
        │   └── storage.py
        ├── modules/
        │   └── video_ingestion/
        │       ├── models.py
        │       ├── repository.py
        │       ├── routes.py
        │       ├── schemas.py
        │       ├── storage_service.py
        │       └── upload_service.py
        └── main.py
```

## Architecture

The backend follows a modular architecture:

- **API layer:** HTTP endpoints and request handling.
- **Schemas:** Request and response validation.
- **Repository layer:** PostgreSQL data access.
- **Service layer:** Application business logic.
- **Storage layer:** RustFS/S3 operations.
- **Core configuration:** Database connections and application settings.

Project-specific business logic belongs in modules under `app/modules/`. Shared infrastructure and reusable services belong in `app/core/`.

## Prerequisites

- Python 3.11 or a compatible Python version
- PostgreSQL 17
- RustFS
- Docker Desktop (for local infrastructure)

The shared infrastructure is defined in:

```text
infrastructure/docker-compose.yml
```

## Installation

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install backend dependencies:

```powershell
pip install -r .\application\backend\requirements.txt
```

## Environment Configuration

The backend loads configuration from the repository-root `.env` file.

Start by creating the root environment file from the example if it does not already exist:

```powershell
Copy-Item .env.example .env
```

Preserve any existing local configuration. Add the following application-specific settings to the root `.env`:

```env
# Backend PostgreSQL configuration
POSTGRES_USER=your_postgres_user
POSTGRES_PASSWORD=your_postgres_password
POSTGRES_HOST=localhost
POSTGRES_PORT=5433
VIDEO_INGESTION_DB_NAME=video_ingestion_db

# Backend RustFS configuration
RUSTFS_ACCESS_KEY=your_rustfs_access_key
RUSTFS_SECRET_KEY=your_rustfs_secret_key
RUSTFS_ENDPOINT_URL=http://localhost:9000
RUSTFS_BUCKET=mlops-datasets
AWS_DEFAULT_REGION=us-east-1

# Multipart upload limits
MAX_VIDEO_SIZE_BYTES=1073741824
MULTIPART_PART_SIZE_BYTES=5242880
MULTIPART_URL_EXPIRY_SECONDS=900
```

The credentials above are placeholders. Use your own local configuration and never commit `.env`.

## Starting Shared Infrastructure

From the repository root:

```powershell
docker compose --env-file .env -f infrastructure/docker-compose.yml up -d
```

This starts the shared infrastructure services, including PostgreSQL, RustFS, and MLflow.

Verify the containers:

```powershell
docker compose --env-file .env -f infrastructure/docker-compose.yml ps
```

Ensure that:

- PostgreSQL is accessible on port `5433`.
- RustFS S3 API is accessible on port `9000`.
- The configured RustFS bucket exists.
- The video ingestion database and schema have been initialized.

## Database Migrations

Video ingestion database files are maintained under:

```text
databases/video_ingestion_db/
├── schema.sql
└── migrations/
    ├── 002_annotation_schema.sql
    └── 003_multipart_completion.sql
```

Apply the base schema and migrations in the documented order when initializing a fresh environment.

Migration `003_multipart_completion.sql` adds completion coordination and recovery fields to upload sessions.

Do not rerun migrations blindly against an existing database. Check the database schema and migration state first.

## Running the Backend

From the repository root:

```powershell
$env:PYTHONPATH = (Resolve-Path .\application\backend\server).Path
```

Start the development server:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Backend base URL:

```text
http://127.0.0.1:8000
```

## API Documentation

FastAPI provides interactive API documentation:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Health endpoint: http://127.0.0.1:8000/health

## Current API Endpoints

Base path:

```text
/api/v1
```

| Method | Endpoint | Description |
|---|---|---|
| GET | `/videos` | List videos with pagination and filters |
| GET | `/videos/{video_id}` | Retrieve video details |
| GET | `/videos/{video_id}/segments` | List processing segments |
| GET | `/videos/{video_id}/frames` | List extracted frames |
| POST | `/videos/upload/initiate` | Initiate multipart upload |
| POST | `/videos/{video_id}/uploads/{upload_session_id}/parts/{part_number}/url` | Generate a presigned part upload URL |
| POST | `/videos/{video_id}/uploads/{upload_session_id}/complete` | Complete multipart upload |

## Multipart Video Upload Workflow

The video ingestion module supports direct browser-to-object-storage uploads.

```text
React Frontend
      |
      | 1. Initiate upload
      v
FastAPI Backend
      |
      | 2. Create upload session
      v
PostgreSQL
      |
      | 3. Generate presigned part URLs
      v
React Frontend
      |
      | 4. Upload file parts directly
      v
RustFS
      |
      | 5. Request server-side completion
      v
FastAPI Backend
      |
      | 6. Reconcile uploaded parts
      | 7. Complete multipart object
      | 8. Verify final object
      v
PostgreSQL
      |
      v
Upload status: UPLOADED
```

### Upload Design

- Maximum supported file size: 1 GiB.
- Multipart part size: 5 MiB.
- Maximum parts: 205.
- Concurrent browser uploads: 4.
- Presigned URL expiry: 900 seconds.
- Part retries: 3.
- Storage bucket: `mlops-datasets`.
- Object key format: `videos/{video_id}/source.mp4`.

The backend reconciles uploaded parts with RustFS rather than trusting client-provided ETags. It validates part sequence, part sizes, ETags, and total file size before completing the object.

Completion leases and recovery checks help coordinate concurrent completion requests and recover from interrupted completion attempts.

## Error Handling

The API uses appropriate HTTP status codes for validation, missing resources, conflicting upload states, expired sessions, and object-storage failures.

The completion endpoint verifies the final object before updating the database to the `UPLOADED` state.

## Development Checks

Compile backend Python modules:

```powershell
python -m compileall -q .\application\backend\server\app
```

Verify that the application imports successfully:

```powershell
$env:PYTHONPATH = (Resolve-Path .\application\backend\server).Path
python -c "from app.main import app; print(app.title)"
```

## Current Scope and Roadmap

### Implemented

- Shared FastAPI application
- PostgreSQL integration
- RustFS object-storage integration
- Video ingestion REST APIs
- Multipart upload initiation
- Presigned part URL generation
- Server-side multipart completion
- Completion coordination and recovery

### Planned

- Kafka transactional outbox
- Video upload completion events
- FFprobe-based video metadata extraction
- Segment coordination
- Distributed frame extraction workers
- Processing retries and dead-letter handling
- Dataset and annotation workflows

Kafka-based event publishing and downstream processing are not yet part of the implemented upload workflow.

---

Part of the [MLOps Platform](../../README.md).