-- migrate:up
-- Milestone 4: stages from script to metadata (plan.md §2, §5-§8; data-model.md "settings", "scenes").
-- Wires the stage workflows and prompt versions, adds the settings the media stages read, and one
-- function that saves a storyboard's scenes in a single statement so a rewritten storyboard keeps
-- the visuals of scenes it did not change.

CREATE FUNCTION settings_media_value_valid(p_key text, v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  t text := coalesce(jsonb_typeof(v), 'missing');
BEGIN
  CASE p_key
    WHEN 'script_rewrite_limit', 'image_regenerate_limit' THEN
      RETURN t = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric BETWEEN 0 AND 5;
    WHEN 'clip_duration_s' THEN
      RETURN t = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric BETWEEN 1 AND 10;
    WHEN 'clip_poll_seconds' THEN
      RETURN t = 'number' AND v::numeric = trunc(v::numeric) AND v::numeric BETWEEN 10 AND 3600;
    WHEN 'voice_speed_range' THEN
      RETURN t = 'array' AND jsonb_array_length(v) = 2
        AND (v ->> 0)::numeric >= 0.5 AND (v ->> 1)::numeric <= 2 AND (v ->> 0)::numeric < (v ->> 1)::numeric;
    WHEN 'mock_media' THEN
      RETURN t = 'object';
    ELSE
      RETURN true;
  END CASE;
EXCEPTION WHEN others THEN
  RETURN false;
END;
$$;
ALTER TABLE settings ADD CONSTRAINT settings_media_values CHECK (settings_media_value_valid(key, value) IS TRUE);

-- script_rewrite_limit: failed script checks sent back for a rewrite before the video fails (FR-503).
-- image_regenerate_limit: extra generations for an image that fails the usability check (FR-604).
-- voice_speed_range: speaking speeds the voiceover may use to bring its length into range (FR-703).
-- clip_duration_s / clip_poll_seconds: clip length requested and how long a clip job waits between polls.
-- mock_media (optional, mock providers only): {"image": "blank"|"refuse", "video_clip": "refuse"|"fail"|
-- "pending"|"fail_scene_NN", "tts": "slow"|"very_slow"} for failure-path tests.
INSERT INTO settings (key, value) VALUES
  ('script_rewrite_limit',   '2'),
  ('image_regenerate_limit', '2'),
  ('voice_speed_range',      '[0.8, 1.2]'),
  ('clip_duration_s',        '5'),
  ('clip_poll_seconds',      '30')
ON CONFLICT (key) DO NOTHING;

UPDATE settings SET value = '{"script_write": "StageScriptWrite", "script_check": "StageScriptCheck",
                              "storyboard": "StageStoryboard1", "images": "StageImages00001",
                              "video_clips": "StageVideoClips1", "voiceover": "StageVoiceover01",
                              "captions": "StageCaptions001", "thumbnail": "StageThumbnail01",
                              "metadata": "StageMetadata001"}'::jsonb || value
 WHERE key = 'stage_workflows';
UPDATE settings SET value = '{"script/write": 1, "script/check": 1, "storyboard/plan": 1, "thumbnail/text": 1,
                              "metadata/write": 1}'::jsonb || value
 WHERE key = 'prompt_versions';

-- When a scene's content last changed (written by storyboard_save only). Images and clips stored after it
-- are current; audio durations and the clip fallback change the row (updated_at) but not its content.
ALTER TABLE scenes ADD COLUMN content_updated_at timestamptz NOT NULL DEFAULT now();

-- Upserts the storyboard's scenes (input: [{scene_no, narration, planned_duration_ms, visual_type,
-- visual_prompt, motion, onscreen_text, shot}]). A scene whose content is unchanged keeps its row and
-- content_updated_at, so stored images newer than the scene's content stay valid; scenes beyond the new count are
-- removed and their assets detached (kept as history). Returns {scene_count, changed}.
CREATE FUNCTION storyboard_save(p_video bigint, p_scenes jsonb) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  n       int := jsonb_array_length(p_scenes);
  changed jsonb;
BEGIN
  IF n < 1 THEN RAISE EXCEPTION 'invalid_input: a storyboard needs at least one scene'; END IF;
  WITH s AS (
    SELECT (x ->> 'scene_no')::smallint AS scene_no, x ->> 'narration' AS narration,
           (x ->> 'planned_duration_ms')::int AS planned_duration_ms, (x ->> 'visual_type')::visual_type AS visual_type,
           x ->> 'visual_prompt' AS visual_prompt, x ->> 'motion' AS motion, nullif(x ->> 'onscreen_text', '') AS onscreen_text,
           x -> 'shot' AS shot
      FROM jsonb_array_elements(p_scenes) x),
  up AS (
    INSERT INTO scenes (video_id, scene_no, narration, planned_duration_ms, visual_type, visual_prompt, motion, onscreen_text, shot)
    SELECT p_video, scene_no, narration, planned_duration_ms, visual_type, visual_prompt, motion, onscreen_text, shot FROM s
    ON CONFLICT (video_id, scene_no) DO UPDATE SET
      narration = EXCLUDED.narration, planned_duration_ms = EXCLUDED.planned_duration_ms,
      visual_type = EXCLUDED.visual_type, visual_prompt = EXCLUDED.visual_prompt, motion = EXCLUDED.motion,
      onscreen_text = EXCLUDED.onscreen_text, shot = EXCLUDED.shot, audio_duration_ms = NULL,
      content_updated_at = now()
     WHERE (scenes.narration, scenes.visual_type, scenes.visual_prompt, scenes.motion, scenes.onscreen_text, scenes.shot)
           IS DISTINCT FROM (EXCLUDED.narration, EXCLUDED.visual_type, EXCLUDED.visual_prompt, EXCLUDED.motion,
                             EXCLUDED.onscreen_text, EXCLUDED.shot)
    RETURNING scene_no)
  SELECT coalesce(jsonb_agg(scene_no ORDER BY scene_no), '[]') INTO changed FROM up;
  UPDATE assets SET scene_id = NULL
   WHERE scene_id IN (SELECT id FROM scenes WHERE video_id = p_video AND scene_no > n);
  DELETE FROM scenes WHERE video_id = p_video AND scene_no > n;
  RETURN jsonb_build_object('scene_count', n, 'changed', changed);
END;
$$;

-- migrate:down
DROP FUNCTION IF EXISTS storyboard_save(bigint, jsonb);
ALTER TABLE scenes DROP COLUMN IF EXISTS content_updated_at;
UPDATE settings SET value = value - 'script/write' - 'script/check' - 'storyboard/plan' - 'thumbnail/text' - 'metadata/write'
 WHERE key = 'prompt_versions';
UPDATE settings SET value = value - 'script_write' - 'script_check' - 'storyboard' - 'images' - 'video_clips'
                    - 'voiceover' - 'captions' - 'thumbnail' - 'metadata'
 WHERE key = 'stage_workflows';
DELETE FROM settings WHERE key IN ('script_rewrite_limit', 'image_regenerate_limit', 'voice_speed_range',
                                   'clip_duration_s', 'clip_poll_seconds', 'mock_media');
ALTER TABLE settings DROP CONSTRAINT IF EXISTS settings_media_values;
DROP FUNCTION IF EXISTS settings_media_value_valid(text, jsonb);
