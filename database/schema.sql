-- StoryToon Centralized Themed Asset Database Schema (Phase 1)
-- Foreign keys must always be enabled by callers via PRAGMA foreign_keys = ON.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS themes (
    theme_id TEXT PRIMARY KEY,
    theme_name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    style_config_json TEXT NOT NULL DEFAULT '{}',
    target_audience TEXT NOT NULL DEFAULT 'children_aged_4_to_12',
    minimum_age INTEGER NOT NULL DEFAULT 4 CHECK (minimum_age >= 1),
    maximum_age INTEGER NOT NULL DEFAULT 12 CHECK (maximum_age >= minimum_age),
    target_duration_seconds REAL NOT NULL DEFAULT 225.0 CHECK (target_duration_seconds > 0 AND target_duration_seconds <= 300.0),
    maximum_duration_seconds REAL NOT NULL DEFAULT 300.0 CHECK (maximum_duration_seconds > 0 AND maximum_duration_seconds <= 300.0),
    narrator_voice_id TEXT,
    character_voice_profiles_json TEXT NOT NULL DEFAULT '{}',
    config_path TEXT,
    version TEXT NOT NULL DEFAULT '1.0',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS characters (
    character_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    species TEXT NOT NULL,
    character_category TEXT NOT NULL CHECK (
        character_category IN ('humanoid', 'quadruped', 'bird', 'reptile', 'aquatic', 'other')
    ),
    rig_type TEXT NOT NULL,
    personality TEXT NOT NULL DEFAULT '',
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    asset_path TEXT,
    file_references_json TEXT NOT NULL DEFAULT '{}',
    width INTEGER CHECK (width IS NULL OR width > 0),
    height INTEGER CHECK (height IS NULL OR height > 0),
    supported_emotions_json TEXT NOT NULL DEFAULT '[]',
    supported_animations_json TEXT NOT NULL DEFAULT '[]',
    en_voice_profile_id TEXT,
    te_voice_profile_id TEXT,
    character_voice_profiles_json TEXT NOT NULL DEFAULT '{}',
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    checksum_sha256 TEXT,
    source_attribution TEXT NOT NULL DEFAULT '',
    licensing_info TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS character_expressions (
    expression_id TEXT PRIMARY KEY,
    character_id TEXT NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
    emotion_name TEXT NOT NULL,
    asset_path TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (character_id, emotion_name)
);

CREATE TABLE IF NOT EXISTS character_animations (
    animation_id TEXT PRIMARY KEY,
    character_id TEXT NOT NULL REFERENCES characters(character_id) ON DELETE CASCADE,
    animation_name TEXT NOT NULL,
    rig_type_required TEXT NOT NULL DEFAULT '',
    config_json TEXT NOT NULL DEFAULT '{}',
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (character_id, animation_name)
);

CREATE TABLE IF NOT EXISTS backgrounds (
    background_id TEXT PRIMARY KEY,
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    display_name TEXT NOT NULL DEFAULT '',
    location_type TEXT NOT NULL,
    scene_description TEXT NOT NULL DEFAULT '',
    time_of_day TEXT NOT NULL DEFAULT 'day',
    lighting TEXT NOT NULL DEFAULT 'soft_natural',
    weather TEXT NOT NULL DEFAULT 'clear',
    width INTEGER NOT NULL DEFAULT 1920 CHECK (width > 0),
    height INTEGER NOT NULL DEFAULT 1080 CHECK (height > 0),
    ground_alignment_y INTEGER NOT NULL DEFAULT 950 CHECK (ground_alignment_y >= 0),
    placement_zones_json TEXT NOT NULL DEFAULT '{}',
    foreground_layer_path TEXT,
    background_layer_path TEXT,
    asset_path TEXT,
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    checksum_sha256 TEXT,
    source_attribution TEXT NOT NULL DEFAULT '',
    licensing_info TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS props (
    prop_id TEXT PRIMARY KEY,
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    display_name TEXT NOT NULL,
    category TEXT NOT NULL,
    width INTEGER CHECK (width IS NULL OR width > 0),
    height INTEGER CHECK (height IS NULL OR height > 0),
    asset_path TEXT,
    is_animated INTEGER NOT NULL DEFAULT 0 CHECK (is_animated IN (0, 1)),
    supported_interactions_json TEXT NOT NULL DEFAULT '[]',
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    checksum_sha256 TEXT,
    source_attribution TEXT NOT NULL DEFAULT '',
    licensing_info TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voice_profiles (
    voice_profile_id TEXT PRIMARY KEY,
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    character_id TEXT REFERENCES characters(character_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('narrator', 'character')),
    language TEXT NOT NULL CHECK (language IN ('en', 'te')),
    voice_id TEXT NOT NULL,
    voice_personality TEXT NOT NULL DEFAULT '',
    supported_emotions_json TEXT NOT NULL DEFAULT '[]',
    speaking_rate TEXT NOT NULL DEFAULT '+0%',
    pitch TEXT NOT NULL DEFAULT '+0Hz',
    volume TEXT NOT NULL DEFAULT '+0%',
    pause_duration REAL NOT NULL DEFAULT 0.5 CHECK (pause_duration >= 0.0 AND pause_duration <= 5.0),
    preview_audio_path TEXT,
    voice_approval_status TEXT NOT NULL DEFAULT 'configured_default' CHECK (
        voice_approval_status IN ('planned', 'configured_default', 'pending_review', 'approved', 'rejected')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS music_tracks (
    track_id TEXT PRIMARY KEY,
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    display_name TEXT NOT NULL,
    mood TEXT NOT NULL,
    duration_seconds REAL CHECK (duration_seconds IS NULL OR duration_seconds >= 0),
    asset_path TEXT,
    loopable INTEGER NOT NULL DEFAULT 1 CHECK (loopable IN (0, 1)),
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    checksum_sha256 TEXT,
    source_attribution TEXT NOT NULL DEFAULT '',
    licensing_info TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sound_effects (
    sfx_id TEXT PRIMARY KEY,
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    display_name TEXT NOT NULL,
    category TEXT NOT NULL,
    duration_seconds REAL CHECK (duration_seconds IS NULL OR duration_seconds >= 0),
    asset_path TEXT,
    approval_status TEXT NOT NULL DEFAULT 'planned' CHECK (
        approval_status IN ('planned', 'draft', 'pending_review', 'approved', 'rejected', 'deprecated')
    ),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    checksum_sha256 TEXT,
    source_attribution TEXT NOT NULL DEFAULT '',
    licensing_info TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asset_tags (
    tag_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS asset_tag_links (
    asset_type TEXT NOT NULL CHECK (
        asset_type IN ('character', 'background', 'prop', 'music', 'sound_effect', 'voice_profile', 'story')
    ),
    asset_id TEXT NOT NULL,
    tag_id INTEGER NOT NULL REFERENCES asset_tags(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (asset_type, asset_id, tag_id)
);

CREATE TABLE IF NOT EXISTS stories (
    story_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    normalized_title TEXT NOT NULL UNIQUE,
    origin_type TEXT NOT NULL DEFAULT 'original_panchatantra_inspired_draft',
    original_script TEXT NOT NULL DEFAULT '',
    script_checksum_sha256 TEXT,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'te', 'bilingual')),
    moral TEXT NOT NULL,
    genre TEXT NOT NULL DEFAULT 'moral_fable',
    target_audience TEXT NOT NULL DEFAULT 'children_aged_4_to_12',
    minimum_age INTEGER NOT NULL DEFAULT 4 CHECK (minimum_age >= 1),
    maximum_age INTEGER NOT NULL DEFAULT 12 CHECK (maximum_age >= minimum_age),
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    target_duration_seconds REAL NOT NULL DEFAULT 225.0 CHECK (target_duration_seconds > 0 AND target_duration_seconds <= 300.0),
    maximum_duration_seconds REAL NOT NULL DEFAULT 300.0 CHECK (maximum_duration_seconds > 0 AND maximum_duration_seconds <= 300.0),
    estimated_duration_seconds REAL CHECK (estimated_duration_seconds IS NULL OR (estimated_duration_seconds > 0 AND estimated_duration_seconds <= maximum_duration_seconds)),
    actual_duration_seconds REAL CHECK (actual_duration_seconds IS NULL OR (actual_duration_seconds > 0 AND actual_duration_seconds <= maximum_duration_seconds)),
    narrator_voice_id TEXT,
    character_voice_profiles_json TEXT NOT NULL DEFAULT '{}',
    required_characters_json TEXT NOT NULL DEFAULT '[]',
    required_environments_json TEXT NOT NULL DEFAULT '[]',
    required_props_json TEXT NOT NULL DEFAULT '[]',
    story_version INTEGER NOT NULL DEFAULT 1 CHECK (story_version >= 1),
    review_status TEXT NOT NULL DEFAULT 'concept_draft' CHECK (
        review_status IN ('concept_draft', 'script_draft', 'pending_review', 'approved', 'rejected')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    story_id TEXT NOT NULL REFERENCES stories(story_id) ON DELETE RESTRICT,
    theme_id TEXT NOT NULL REFERENCES themes(theme_id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'te', 'bilingual')),
    target_audience TEXT NOT NULL DEFAULT 'children_aged_4_to_12',
    minimum_age INTEGER NOT NULL DEFAULT 4,
    maximum_age INTEGER NOT NULL DEFAULT 12,
    target_duration_seconds REAL NOT NULL DEFAULT 225.0 CHECK (target_duration_seconds > 0 AND target_duration_seconds <= 300.0),
    maximum_duration_seconds REAL NOT NULL DEFAULT 300.0 CHECK (maximum_duration_seconds > 0 AND maximum_duration_seconds <= 300.0),
    estimated_duration_seconds REAL,
    actual_duration_seconds REAL,
    narrator_voice_id TEXT,
    character_voice_profiles_json TEXT NOT NULL DEFAULT '{}',
    workspace_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned' CHECK (
        status IN ('planned', 'in_progress', 'rendered', 'validated', 'failed')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scenes (
    scene_pk INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    scene_number INTEGER NOT NULL CHECK (scene_number >= 1),
    background_id TEXT REFERENCES backgrounds(background_id) ON DELETE RESTRICT,
    summary TEXT NOT NULL DEFAULT '',
    estimated_duration_seconds REAL,
    actual_duration_seconds REAL,
    script_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (project_id, scene_number)
);

CREATE TABLE IF NOT EXISTS scene_assets (
    link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scene_pk INTEGER NOT NULL REFERENCES scenes(scene_pk) ON DELETE CASCADE,
    asset_type TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    placement_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS video_exports (
    export_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    language TEXT NOT NULL CHECK (language IN ('en', 'te')),
    resolution TEXT NOT NULL DEFAULT '1920x1080',
    fps INTEGER NOT NULL DEFAULT 30,
    output_path TEXT NOT NULL,
    actual_duration_seconds REAL CHECK (actual_duration_seconds IS NULL OR actual_duration_seconds <= 300.0),
    maximum_duration_seconds REAL NOT NULL DEFAULT 300.0 CHECK (maximum_duration_seconds <= 300.0),
    duration_validated INTEGER NOT NULL DEFAULT 0 CHECK (duration_validated IN (0, 1)),
    checksum_sha256 TEXT,
    export_status TEXT NOT NULL DEFAULT 'pending' CHECK (
        export_status IN ('pending', 'rendered', 'validated', 'failed')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Search and lookup indexes
CREATE INDEX IF NOT EXISTS idx_characters_theme_status ON characters(theme_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_characters_species ON characters(species);
CREATE INDEX IF NOT EXISTS idx_backgrounds_theme_status ON backgrounds(theme_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_backgrounds_location ON backgrounds(location_type);
CREATE INDEX IF NOT EXISTS idx_props_theme_status ON props(theme_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_voices_theme_lang_role ON voice_profiles(theme_id, language, role);
CREATE INDEX IF NOT EXISTS idx_music_theme_mood ON music_tracks(theme_id, mood);
CREATE INDEX IF NOT EXISTS idx_sfx_theme_cat ON sound_effects(theme_id, category);
CREATE INDEX IF NOT EXISTS idx_tag_links_lookup ON asset_tag_links(asset_type, asset_id);
CREATE INDEX IF NOT EXISTS idx_stories_theme_status ON stories(theme_id, review_status);
CREATE INDEX IF NOT EXISTS idx_projects_story ON projects(story_id);
CREATE INDEX IF NOT EXISTS idx_video_exports_project ON video_exports(project_id, language);
