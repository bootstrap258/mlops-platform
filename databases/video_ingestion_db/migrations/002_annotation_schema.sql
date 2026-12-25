
-- ============================================================
-- Migration: 002_annotation_schema
-- Project:   Video Ingestion Platform
-- Purpose:   Annotation workflow for detection, classification
--            and semantic/instance segmentation.
-- Database:  video_ingestion_db
-- Requires:  Phase 1 frames table
-- ============================================================

BEGIN;

-- ------------------------------------------------------------
-- 1. Annotation projects
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotation_projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    name VARCHAR(200) NOT NULL,
    description TEXT,

    task_type VARCHAR(30) NOT NULL
        CHECK (task_type IN (
            'OBJECT_DETECTION',
            'CLASSIFICATION',
            'SEGMENTATION'
        )),

    annotation_mode VARCHAR(30) NOT NULL
        CHECK (annotation_mode IN (
            'SINGLE_LABEL',
            'MULTI_LABEL',
            'INSTANCE',
            'SEMANTIC'
        )),

    status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN (
            'DRAFT', 'ACTIVE', 'COMPLETED', 'ARCHIVED'
        )),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT ck_annotation_project_mode
        CHECK (
            (task_type = 'CLASSIFICATION'
                AND annotation_mode IN ('SINGLE_LABEL', 'MULTI_LABEL'))
            OR
            (task_type = 'OBJECT_DETECTION'
                AND annotation_mode = 'INSTANCE')
            OR
            (task_type = 'SEGMENTATION'
                AND annotation_mode IN ('INSTANCE', 'SEMANTIC'))
        ),

    CONSTRAINT uq_annotation_project_id
        UNIQUE (id)
);

COMMENT ON TABLE annotation_projects IS
'Annotation workspaces for object detection, classification and segmentation.';

COMMENT ON COLUMN annotation_projects.annotation_mode IS
'Classification supports SINGLE_LABEL/MULTI_LABEL; detection uses INSTANCE; segmentation supports INSTANCE/SEMANTIC.';


-- ------------------------------------------------------------
-- 2. Annotation categories
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotation_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    project_id UUID NOT NULL,
    category_key VARCHAR(100) NOT NULL,
    display_name VARCHAR(150) NOT NULL,
    supercategory VARCHAR(100),
    color VARCHAR(20),
    attributes_schema JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_annotation_categories_project
        FOREIGN KEY (project_id)
        REFERENCES annotation_projects(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_annotation_category_key
        UNIQUE (project_id, category_key),

    CONSTRAINT uq_annotation_category_project
        UNIQUE (id, project_id),

    CONSTRAINT ck_annotation_category_schema
        CHECK (jsonb_typeof(attributes_schema) = 'object')
);

COMMENT ON TABLE annotation_categories IS
'Project-specific class definitions shared by all annotation task types.';


-- ------------------------------------------------------------
-- 3. Annotation tasks
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotation_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    project_id UUID NOT NULL,
    frame_id UUID NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN (
            'PENDING',
            'IN_PROGRESS',
            'SUBMITTED',
            'APPROVED',
            'REJECTED'
        )),

    assigned_to VARCHAR(255),
    reviewed_by VARCHAR(255),

    priority SMALLINT NOT NULL DEFAULT 3
        CHECK (priority BETWEEN 1 AND 5),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_annotation_tasks_project
        FOREIGN KEY (project_id)
        REFERENCES annotation_projects(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_annotation_tasks_frame
        FOREIGN KEY (frame_id)
        REFERENCES frames(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_annotation_task_frame
        UNIQUE (project_id, frame_id),

    CONSTRAINT uq_annotation_task_project
        UNIQUE (id, project_id)
);

COMMENT ON TABLE annotation_tasks IS
'Unit of annotation work associated with one extracted video frame.';


-- ------------------------------------------------------------
-- 4. Annotation revisions
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotation_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    task_id UUID NOT NULL,
    project_id UUID NOT NULL,

    revision_number INTEGER NOT NULL
        CHECK (revision_number > 0),

    status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN (
            'DRAFT',
            'SUBMITTED',
            'APPROVED',
            'REJECTED'
        )),

    created_by VARCHAR(255) NOT NULL,
    reviewed_by VARCHAR(255),
    review_comment TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    submitted_at TIMESTAMPTZ,
    reviewed_at TIMESTAMPTZ,

    CONSTRAINT fk_annotation_revision_task
        FOREIGN KEY (task_id, project_id)
        REFERENCES annotation_tasks(id, project_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_annotation_revision_number
        UNIQUE (task_id, revision_number),

    CONSTRAINT uq_annotation_revision_project
        UNIQUE (id, project_id)
);

COMMENT ON TABLE annotation_revisions IS
'Version history for annotation tasks. Each correction creates a new revision.';


-- ------------------------------------------------------------
-- 5. Annotation documents
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    revision_id UUID NOT NULL UNIQUE,
    project_id UUID NOT NULL,

    image_width INTEGER NOT NULL CHECK (image_width > 0),
    image_height INTEGER NOT NULL CHECK (image_height > 0),

    annotation_format VARCHAR(30) NOT NULL DEFAULT 'INTERNAL_V1',

    attributes JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_annotations_revision
        FOREIGN KEY (revision_id, project_id)
        REFERENCES annotation_revisions(id, project_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_annotation_document_project
        UNIQUE (id, project_id),

    CONSTRAINT ck_annotation_document_attributes
        CHECK (jsonb_typeof(attributes) = 'object')
);

COMMENT ON TABLE annotations IS
'Annotation document containing labels and object/region annotations for one revision.';



-- ------------------------------------------------------------
-- Validate annotation dimensions against source frame
-- ------------------------------------------------------------

CREATE OR REPLACE FUNCTION validate_annotation_frame_dimensions()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    source_width INTEGER;
    source_height INTEGER;
BEGIN
    SELECT f.width, f.height
    INTO source_width, source_height
    FROM annotation_revisions r
    JOIN annotation_tasks t ON t.id = r.task_id
    JOIN frames f ON f.id = t.frame_id
    WHERE r.id = NEW.revision_id
      AND r.project_id = NEW.project_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Unable to find source frame for annotation revision';
    END IF;

    IF NEW.image_width <> source_width
       OR NEW.image_height <> source_height THEN
        RAISE EXCEPTION
            'Annotation dimensions (%) x (%) do not match source frame (%) x (%)',
            NEW.image_width, NEW.image_height,
            source_width, source_height;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_validate_annotation_frame_dimensions
BEFORE INSERT OR UPDATE ON annotations
FOR EACH ROW
EXECUTE FUNCTION validate_annotation_frame_dimensions();

-- ------------------------------------------------------------
-- 6. Image-level classification labels
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotation_labels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    annotation_id UUID NOT NULL,
    project_id UUID NOT NULL,
    category_id UUID NOT NULL,

    confidence NUMERIC(6,5)
        CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),

    attributes JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_annotation_label_document
        FOREIGN KEY (annotation_id, project_id)
        REFERENCES annotations(id, project_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_annotation_label_category
        FOREIGN KEY (category_id, project_id)
        REFERENCES annotation_categories(id, project_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_annotation_label
        UNIQUE (annotation_id, category_id),

    CONSTRAINT ck_annotation_label_attributes
        CHECK (jsonb_typeof(attributes) = 'object')
);

COMMENT ON TABLE annotation_labels IS
'Image-level classification labels, supporting single-label and multi-label projects.';


-- ------------------------------------------------------------
-- Validate classification labels
-- ------------------------------------------------------------

CREATE OR REPLACE FUNCTION validate_annotation_label()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    project_task_type VARCHAR(30);
    project_mode VARCHAR(30);
    existing_label_count INTEGER;
BEGIN
    SELECT p.task_type, p.annotation_mode
    INTO project_task_type, project_mode
    FROM annotations a
    JOIN annotation_projects p ON p.id = a.project_id
    WHERE a.id = NEW.annotation_id
      AND a.project_id = NEW.project_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Annotation document or project not found';
    END IF;

    IF project_task_type <> 'CLASSIFICATION' THEN
        RAISE EXCEPTION
            'Image-level labels are only allowed in CLASSIFICATION projects';
    END IF;

    IF project_mode = 'SINGLE_LABEL' THEN

        -- Serialize label changes for this annotation document.
        PERFORM 1
        FROM annotations
        WHERE id = NEW.annotation_id
        FOR UPDATE;

        SELECT COUNT(*)
        INTO existing_label_count
        FROM annotation_labels
        WHERE annotation_id = NEW.annotation_id
          AND id <> NEW.id;

        IF existing_label_count > 0 THEN
            RAISE EXCEPTION
                'SINGLE_LABEL projects allow only one category per image';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_validate_annotation_label
BEFORE INSERT OR UPDATE ON annotation_labels
FOR EACH ROW
EXECUTE FUNCTION validate_annotation_label();

-- ------------------------------------------------------------
-- 7. Object and region annotations
-- ------------------------------------------------------------

CREATE TABLE IF NOT EXISTS annotation_objects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    annotation_id UUID NOT NULL,
    project_id UUID NOT NULL,
    category_id UUID NOT NULL,

    geometry_type VARCHAR(20) NOT NULL
        CHECK (geometry_type IN ('BBOX', 'POLYGON', 'MASK')),

    -- Bounding box coordinates in image pixels.
    bbox_x DOUBLE PRECISION,
    bbox_y DOUBLE PRECISION,
    bbox_width DOUBLE PRECISION,
    bbox_height DOUBLE PRECISION,

    -- Polygon or multi-polygon geometry.
    -- Coordinates are represented in image pixel space.
    segmentation_data JSONB,

    -- Raster mask stored in RustFS.
    segmentation_object_key TEXT,
    segmentation_metadata JSONB,

    attributes JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_annotation_object_document
        FOREIGN KEY (annotation_id, project_id)
        REFERENCES annotations(id, project_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_annotation_object_category
        FOREIGN KEY (category_id, project_id)
        REFERENCES annotation_categories(id, project_id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_annotation_object_geometry
        CHECK (
            (
                geometry_type = 'BBOX'
                AND bbox_x IS NOT NULL
                AND bbox_y IS NOT NULL
                AND bbox_width IS NOT NULL
                AND bbox_height IS NOT NULL
                AND bbox_x >= 0
                AND bbox_y >= 0
                AND bbox_width > 0
                AND bbox_height > 0
                AND segmentation_data IS NULL
                AND segmentation_object_key IS NULL
            )
            OR
            (
                geometry_type = 'POLYGON'
                AND segmentation_data IS NOT NULL
                AND jsonb_typeof(segmentation_data) = 'object'
                AND bbox_x IS NULL
                AND bbox_y IS NULL
                AND bbox_width IS NULL
                AND bbox_height IS NULL
                AND segmentation_object_key IS NULL
            )
            OR
            (
                geometry_type = 'MASK'
                AND segmentation_object_key IS NOT NULL
                AND segmentation_object_key <> ''
                AND bbox_x IS NULL
                AND bbox_y IS NULL
                AND bbox_width IS NULL
                AND bbox_height IS NULL
                AND segmentation_data IS NULL
            )
        ),

    CONSTRAINT ck_annotation_object_attributes
        CHECK (jsonb_typeof(attributes) = 'object'),

    CONSTRAINT ck_annotation_object_mask_metadata
        CHECK (
            segmentation_metadata IS NULL
            OR jsonb_typeof(segmentation_metadata) = 'object'
        )
);

COMMENT ON TABLE annotation_objects IS
'Individual objects or regions supporting bounding boxes, polygons and raster masks.';

COMMENT ON COLUMN annotation_objects.segmentation_data IS
'Polygon or multi-polygon coordinates in image pixel space, stored as structured JSONB.';

COMMENT ON COLUMN annotation_objects.segmentation_object_key IS
'RustFS object key for raster segmentation masks.';


-- ------------------------------------------------------------
-- Validate annotation geometry against project and frame
-- ------------------------------------------------------------

CREATE OR REPLACE FUNCTION validate_annotation_object_geometry()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    project_task_type VARCHAR(30);
    project_mode VARCHAR(30);
    source_width INTEGER;
    source_height INTEGER;
    mask_width INTEGER;
    mask_height INTEGER;
BEGIN
    SELECT
        p.task_type,
        p.annotation_mode,
        a.image_width,
        a.image_height
    INTO
        project_task_type,
        project_mode,
        source_width,
        source_height
    FROM annotations a
    JOIN annotation_projects p ON p.id = a.project_id
    WHERE a.id = NEW.annotation_id
      AND a.project_id = NEW.project_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Annotation document or project not found';
    END IF;

    -- Object detection: bounding boxes only.
    IF project_task_type = 'OBJECT_DETECTION' THEN

        IF NEW.geometry_type <> 'BBOX' THEN
            RAISE EXCEPTION
                'OBJECT_DETECTION projects only support BBOX geometry';
        END IF;

        IF NEW.bbox_x + NEW.bbox_width > source_width
           OR NEW.bbox_y + NEW.bbox_height > source_height THEN
            RAISE EXCEPTION
                'Bounding box exceeds image boundaries (%) x (%)',
                source_width, source_height;
        END IF;

    -- Segmentation: polygons and raster masks.
    ELSIF project_task_type = 'SEGMENTATION' THEN

        IF NEW.geometry_type NOT IN ('POLYGON', 'MASK') THEN
            RAISE EXCEPTION
                'SEGMENTATION projects support POLYGON or MASK geometry';
        END IF;

        IF NEW.geometry_type = 'POLYGON' THEN

            IF NEW.segmentation_data->>'type'
                IS DISTINCT FROM 'Polygon'
            AND NEW.segmentation_data->>'type'
                IS DISTINCT FROM 'MultiPolygon' THEN
                RAISE EXCEPTION
                    'Polygon geometry must use GeoJSON Polygon or MultiPolygon';
            END IF;

            IF jsonb_typeof(
                NEW.segmentation_data->'coordinates'
            ) <> 'array' THEN
                RAISE EXCEPTION
                    'Polygon coordinates must be a JSON array';
            END IF;

        ELSIF NEW.geometry_type = 'MASK' THEN

            IF NEW.segmentation_metadata IS NULL THEN
                RAISE EXCEPTION
                    'Raster masks require segmentation metadata';
            END IF;

            IF COALESCE(
                NEW.segmentation_metadata->>'width', ''
            ) !~ '^[0-9]+$'
            OR COALESCE(
                NEW.segmentation_metadata->>'height', ''
            ) !~ '^[0-9]+$' THEN
                RAISE EXCEPTION
                    'Mask metadata must contain numeric width and height';
            END IF;

            mask_width :=
                (NEW.segmentation_metadata->>'width')::INTEGER;

            mask_height :=
                (NEW.segmentation_metadata->>'height')::INTEGER;

            IF mask_width <> source_width
               OR mask_height <> source_height THEN
                RAISE EXCEPTION
                    'Mask dimensions must match source frame dimensions (%) x (%)',
                    source_width, source_height;
            END IF;

        END IF;

    ELSE
        RAISE EXCEPTION
            'Annotation objects are not supported for CLASSIFICATION projects';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_validate_annotation_object_geometry
BEFORE INSERT OR UPDATE ON annotation_objects
FOR EACH ROW
EXECUTE FUNCTION validate_annotation_object_geometry();


-- ------------------------------------------------------------
-- 8. Indexes for annotation dashboard queries
-- ------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_annotation_projects_status
    ON annotation_projects(status);

CREATE INDEX IF NOT EXISTS idx_annotation_categories_project
    ON annotation_categories(project_id);

CREATE INDEX IF NOT EXISTS idx_annotation_tasks_project_status
    ON annotation_tasks(project_id, status);

CREATE INDEX IF NOT EXISTS idx_annotation_tasks_assigned
    ON annotation_tasks(assigned_to, status);

CREATE INDEX IF NOT EXISTS idx_annotation_tasks_frame
    ON annotation_tasks(frame_id);

CREATE INDEX IF NOT EXISTS idx_annotation_revisions_task
    ON annotation_revisions(task_id, revision_number DESC);

CREATE INDEX IF NOT EXISTS idx_annotation_revisions_status
    ON annotation_revisions(status);

CREATE INDEX IF NOT EXISTS idx_annotation_labels_document
    ON annotation_labels(annotation_id);

CREATE INDEX IF NOT EXISTS idx_annotation_objects_document
    ON annotation_objects(annotation_id);

CREATE INDEX IF NOT EXISTS idx_annotation_objects_category
    ON annotation_objects(category_id);


CREATE OR REPLACE FUNCTION prevent_approved_annotation_changes()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    target_revision_id UUID;
    revision_status VARCHAR(20);
    revision_ids UUID[] := ARRAY[]::UUID[];
BEGIN
    -- Collect the original revision when updating or deleting.
    IF TG_OP IN ('UPDATE', 'DELETE') THEN

        IF TG_TABLE_NAME = 'annotations' THEN
            revision_ids := array_append(
                revision_ids, OLD.revision_id
            );
        ELSE
            SELECT revision_id
            INTO target_revision_id
            FROM annotations
            WHERE id = OLD.annotation_id;

            IF target_revision_id IS NOT NULL THEN
                revision_ids := array_append(
                    revision_ids, target_revision_id
                );
            END IF;
        END IF;
    END IF;

    -- Collect the destination revision when inserting or updating.
    IF TG_OP IN ('INSERT', 'UPDATE') THEN

        IF TG_TABLE_NAME = 'annotations' THEN
            revision_ids := array_append(
                revision_ids, NEW.revision_id
            );
        ELSE
            SELECT revision_id
            INTO target_revision_id
            FROM annotations
            WHERE id = NEW.annotation_id;

            IF target_revision_id IS NOT NULL THEN
                revision_ids := array_append(
                    revision_ids, target_revision_id
                );
            END IF;
        END IF;
    END IF;

    -- Reject the operation if either revision is approved.
    FOREACH target_revision_id IN ARRAY revision_ids
    LOOP
        SELECT status
        INTO revision_status
        FROM annotation_revisions
        WHERE id = target_revision_id;

        IF revision_status = 'APPROVED' THEN
            RAISE EXCEPTION
                'Approved annotation revisions are immutable. Create a new revision.';
        END IF;
    END LOOP;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

-- ------------------------------------------------------------
-- 9. Approved revision immutability
-- ------------------------------------------------------------


CREATE TRIGGER trg_annotations_immutable
BEFORE INSERT OR UPDATE OR DELETE ON annotations
FOR EACH ROW
EXECUTE FUNCTION prevent_approved_annotation_changes();

CREATE TRIGGER trg_annotation_labels_immutable
BEFORE INSERT OR UPDATE OR DELETE ON annotation_labels
FOR EACH ROW
EXECUTE FUNCTION prevent_approved_annotation_changes();

CREATE TRIGGER trg_annotation_objects_immutable
BEFORE INSERT OR UPDATE OR DELETE ON annotation_objects
FOR EACH ROW
EXECUTE FUNCTION prevent_approved_annotation_changes();


-- Prevent modifying or deleting an already approved revision.
CREATE OR REPLACE FUNCTION prevent_approved_revision_changes()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status = 'APPROVED' THEN
        RAISE EXCEPTION
            'Approved revisions are immutable. Create a new revision.';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_approved_revision_immutable
BEFORE UPDATE OR DELETE ON annotation_revisions
FOR EACH ROW
EXECUTE FUNCTION prevent_approved_revision_changes();


-- ------------------------------------------------------------
-- 10. Documentation
-- ------------------------------------------------------------

COMMENT ON FUNCTION prevent_approved_annotation_changes() IS
'Blocks changes to annotation documents, labels and objects once their revision is approved.';

COMMENT ON FUNCTION prevent_approved_revision_changes() IS
'Prevents updates and deletes of approved annotation revisions.';

COMMIT;
