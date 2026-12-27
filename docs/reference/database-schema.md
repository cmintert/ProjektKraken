# Database Schema Reference

This file is generated from `src/services/migrations/schema.py`.
Do not edit it manually.

## Entity Relationship Diagram

```{mermaid}
erDiagram
    system_meta {
        TEXT key PK
        TEXT value
    }

    entities {
        TEXT id PK
        TEXT type
        TEXT name
        TEXT description
        JSON attributes
        REAL created_at
        REAL modified_at
    }

    events {
        TEXT id PK
        TEXT type
        TEXT name
        REAL lore_date
        REAL lore_duration
        TEXT description
        JSON attributes
        REAL created_at
        REAL modified_at
    }

    relations {
        TEXT id PK
        TEXT source_id
        TEXT target_id
        TEXT rel_type
        JSON attributes
        REAL created_at
    }

    calendar_config {
        TEXT id PK
        TEXT name
        TEXT config_json
        INTEGER is_active
        REAL created_at
        REAL modified_at
    }

    maps {
        TEXT id PK
        TEXT name
        TEXT image_path
        TEXT description
        JSON attributes
        REAL created_at
        REAL modified_at
    }

    markers {
        TEXT id PK
        TEXT map_id
        TEXT object_id
        TEXT object_type
        REAL x
        REAL y
        TEXT label
        JSON attributes
        REAL created_at
        REAL modified_at
        TEXT feature_type
        TEXT geometry
        TEXT style
    }

    feature_geometry_states {
        TEXT id PK
        TEXT marker_id
        REAL effective_date
        TEXT geometry
        REAL anchor_x
        REAL anchor_y
        REAL created_at
        REAL modified_at
        TEXT anchor_event_id
        TEXT anchor_endpoint
        INTEGER anchor_offset_seconds
    }

    moving_features {
        TEXT id PK
        TEXT marker_id
        REAL t_start
        REAL t_end
        JSON trajectory
        JSON properties
        REAL created_at
    }

    image_attachments {
        TEXT id PK
        TEXT owner_type
        TEXT owner_id
        TEXT image_rel_path
        TEXT thumb_rel_path
        TEXT caption
        INTEGER order_index
        REAL created_at
        TEXT resolution
        TEXT source
    }

    tags {
        TEXT id PK
        TEXT name
        TEXT color
        REAL created_at
    }

    event_tags {
        TEXT event_id
        TEXT tag_id
        REAL created_at
    }

    entity_tags {
        TEXT entity_id
        TEXT tag_id
        REAL created_at
    }

    embeddings {
        TEXT id PK
        TEXT object_type
        TEXT object_id
        TEXT model
        BLOB vector
        INTEGER vector_dim
        TEXT text_snippet
        TEXT text_hash
        JSON metadata
        REAL created_at
    }

    command_history {
        INTEGER id PK
        TEXT world_id
        TEXT session_id
        TEXT command_type
        TEXT command_data
        TEXT description
        REAL timestamp
        BOOLEAN is_executed
        TEXT aggregate_id
        TEXT aggregate_type
        BOOLEAN is_snapshot
    }

    edit_sessions {
        TEXT session_id PK
        TEXT world_id
        REAL started_at
        REAL ended_at
        TEXT app_version
    }

    migration_history {
        INTEGER version PK
        TEXT migration_id
        TEXT app_version
        REAL completed_at
        TEXT origin
    }

    markers }o--|| maps : "map_id"
    feature_geometry_states }o--|| markers : "marker_id"
    feature_geometry_states }o--|| events : "anchor_event_id"
    moving_features }o--|| markers : "marker_id"
    event_tags }o--|| events : "event_id"
    event_tags }o--|| tags : "tag_id"
    entity_tags }o--|| entities : "entity_id"
    entity_tags }o--|| tags : "tag_id"
```

## Table Definitions

### `system_meta`

| Column | Type | Constraints |
|--------|------|-------------|
| `key` | TEXT | PRIMARY KEY |
| `value` | TEXT |  |

### `entities`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `type` | TEXT | NOT NULL |
| `name` | TEXT | NOT NULL |
| `description` | TEXT |  |
| `attributes` | JSON | DEFAULT '{}' |
| `created_at` | REAL |  |
| `modified_at` | REAL |  |

### `events`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `type` | TEXT | NOT NULL |
| `name` | TEXT | NOT NULL |
| `lore_date` | REAL |  |
| `lore_duration` | REAL | DEFAULT 0.0 |
| `description` | TEXT |  |
| `attributes` | JSON | DEFAULT '{}' |
| `created_at` | REAL |  |
| `modified_at` | REAL |  |

**Indexes:** `idx_events_date`

### `relations`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `source_id` | TEXT | NOT NULL |
| `target_id` | TEXT | NOT NULL |
| `rel_type` | TEXT | NOT NULL |
| `attributes` | JSON | DEFAULT '{}' |
| `created_at` | REAL |  |

**Indexes:** `idx_relations_source`, `idx_relations_target`

### `calendar_config`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `name` | TEXT | NOT NULL |
| `config_json` | TEXT | NOT NULL |
| `is_active` | INTEGER | DEFAULT 0 |
| `created_at` | REAL |  |
| `modified_at` | REAL |  |

### `maps`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `name` | TEXT | NOT NULL |
| `image_path` | TEXT | NOT NULL |
| `description` | TEXT |  |
| `attributes` | JSON | DEFAULT '{}' |
| `created_at` | REAL |  |
| `modified_at` | REAL |  |

### `markers`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `map_id` | TEXT | NOT NULL |
| `object_id` | TEXT | NOT NULL |
| `object_type` | TEXT | NOT NULL |
| `x` | REAL | NOT NULL |
| `y` | REAL | NOT NULL |
| `label` | TEXT |  |
| `attributes` | JSON | DEFAULT '{}' |
| `created_at` | REAL |  |
| `modified_at` | REAL |  |
| `feature_type` | TEXT | DEFAULT 'point' |
| `geometry` | TEXT |  |
| `style` | TEXT |  |

**Indexes:** `idx_markers_map`, `idx_markers_object`

### `feature_geometry_states`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `marker_id` | TEXT | NOT NULL |
| `effective_date` | REAL | NOT NULL |
| `geometry` | TEXT | NOT NULL |
| `anchor_x` | REAL | NOT NULL |
| `anchor_y` | REAL | NOT NULL |
| `created_at` | REAL | NOT NULL |
| `modified_at` | REAL | NOT NULL |
| `anchor_event_id` | TEXT |  |
| `anchor_endpoint` | TEXT |  |
| `anchor_offset_seconds` | INTEGER |  |

Each row replaces a path or region's Base Geometry from `effective_date` until a later row becomes applicable. The stored anchor is recalculated from `geometry`; styles and labels remain properties of the parent marker.

Here and in `markers`, `geometry` is JSON with coordinates from 0 to 1. A path or plain region is a list of `{x, y}` points. A region with holes is `{outer, holes}`. A region with two or more parts is `{polygons: [{outer, holes}, ...]}`; a region with one part never uses that form.

**Indexes:** `uq_feature_geometry_state_date`, `idx_feature_geometry_state_event`

### `moving_features`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `marker_id` | TEXT | NOT NULL |
| `t_start` | REAL | NOT NULL |
| `t_end` | REAL | NOT NULL |
| `trajectory` | JSON | NOT NULL, -- OGC MF-JSON MovingPoint |
| `properties` | JSON | DEFAULT '{}', -- Versioned editor metadata and extensions |
| `created_at` | REAL |  |

`trajectory` stores an OGC MF-JSON `MovingPoint` with parallel `coordinates` and `datetimes` arrays. For example:

```json
{"type":"MovingPoint","coordinates":[[0.25,0.5],[0.75,0.5]],"datetimes":[10.0,20.0],"interpolation":"Linear"}
```

The parallel `properties` object may contain unrelated extension data. Its `kraken_trajectory` member is versioned authoring metadata schema version 2. `points` assign stable UUIDs and classify each coordinate as a `timed` location or automatic `route` point. `legs` connect consecutive timed locations with a `linear` or `step` mode and `distance` timing.

MF-JSON remains the fully dated playback projection. Missing, unsupported, malformed, or inconsistent authoring metadata makes the trajectory incompatible; it is logged and deleted during map trajectory load.

**Indexes:** `idx_moving_features_marker`, `idx_moving_features_time`

### `image_attachments`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `owner_type` | TEXT | NOT NULL |
| `owner_id` | TEXT | NOT NULL |
| `image_rel_path` | TEXT | NOT NULL |
| `thumb_rel_path` | TEXT |  |
| `caption` | TEXT |  |
| `order_index` | INTEGER | DEFAULT 0 |
| `created_at` | REAL |  |
| `resolution` | TEXT |  |
| `source` | TEXT |  |

**Indexes:** `idx_attachments_owner`

### `tags`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `name` | TEXT | NOT NULL UNIQUE |
| `color` | TEXT |  |
| `created_at` | REAL | NOT NULL |

**Indexes:** `idx_tags_name`

### `event_tags`

| Column | Type | Constraints |
|--------|------|-------------|
| `event_id` | TEXT | NOT NULL |
| `tag_id` | TEXT | NOT NULL |
| `created_at` | REAL | NOT NULL |

**Indexes:** `idx_event_tags_event`, `idx_event_tags_tag`

### `entity_tags`

| Column | Type | Constraints |
|--------|------|-------------|
| `entity_id` | TEXT | NOT NULL |
| `tag_id` | TEXT | NOT NULL |
| `created_at` | REAL | NOT NULL |

**Indexes:** `idx_entity_tags_entity`, `idx_entity_tags_tag`

### `embeddings`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | TEXT | PRIMARY KEY |
| `object_type` | TEXT | NOT NULL |
| `object_id` | TEXT | NOT NULL |
| `model` | TEXT | NOT NULL |
| `vector` | BLOB | NOT NULL |
| `vector_dim` | INTEGER | NOT NULL |
| `text_snippet` | TEXT |  |
| `text_hash` | TEXT |  |
| `metadata` | JSON | DEFAULT '{}' |
| `created_at` | REAL | NOT NULL |

**Indexes:** `uq_embeddings_obj_model`, `idx_embeddings_model_dim`, `idx_embeddings_object`, `idx_embeddings_created_at`

### `command_history`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT |
| `world_id` | TEXT | NOT NULL |
| `session_id` | TEXT | NOT NULL |
| `command_type` | TEXT | NOT NULL |
| `command_data` | TEXT | NOT NULL |
| `description` | TEXT |  |
| `timestamp` | REAL | NOT NULL |
| `is_executed` | BOOLEAN | DEFAULT 1 |
| `aggregate_id` | TEXT |  |
| `aggregate_type` | TEXT |  |
| `is_snapshot` | BOOLEAN | DEFAULT 0 |

**Indexes:** `idx_ch_world_time`, `idx_ch_session`, `idx_ch_aggregate`

### `edit_sessions`

| Column | Type | Constraints |
|--------|------|-------------|
| `session_id` | TEXT | PRIMARY KEY |
| `world_id` | TEXT | NOT NULL |
| `started_at` | REAL | NOT NULL |
| `ended_at` | REAL |  |
| `app_version` | TEXT |  |

### `migration_history`

| Column | Type | Constraints |
|--------|------|-------------|
| `version` | INTEGER | PRIMARY KEY |
| `migration_id` | TEXT | NOT NULL UNIQUE |
| `app_version` | TEXT | NOT NULL |
| `completed_at` | REAL | NOT NULL |
| `origin` | TEXT | NOT NULL CHECK(origin IN ('created', 'upgraded')) |

