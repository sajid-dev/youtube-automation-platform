-- migrate:up
-- Drive and working-folder paths (spec FR-1101, plan.md §4, constitution IV). Used by int-drive-folder
-- and int-drive-file so that every path is computed and checked in one place.
--
--   YouTube-Automation/                       system root (owner _global)
--     Channels/                               shared parent (owner _global)
--       <Channel-Name>/{Brand,Content-Calendar,Daily-Production/YYYY-MM-DD/video-NNN-<topic-slug>}
--     Daily-Summaries/                        owner _global
-- drive_folders.path is stored without the root prefix except for the root row itself.

-- Folder-safe name: letters, digits and single dashes ("Cooking Science!" -> "Cooking-Science").
CREATE FUNCTION drive_name(t text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT trim(BOTH '-' FROM regexp_replace(coalesce(t, ''), '[^A-Za-z0-9]+', '-', 'g'))
$$;

CREATE FUNCTION topic_slug(t text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT coalesce(nullif(trim(BOTH '-' FROM left(
           trim(BOTH '-' FROM regexp_replace(lower(coalesce(t, '')), '[^a-z0-9]+', '-', 'g')), 40)), ''),
         'untitled')
$$;

-- Two channels must never share a Drive tree.
CREATE UNIQUE INDEX channels_drive_name ON channels (lower(drive_name(display_name)));
ALTER TABLE channels ADD CONSTRAINT channels_display_name_usable CHECK (drive_name(display_name) <> '');

CREATE FUNCTION channel_drive_path(p_channel_id bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN status = 'system' THEN 'Daily-Summaries'
              ELSE 'Channels/' || drive_name(display_name) END
    FROM channels WHERE id = p_channel_id
$$;

-- Video folder: NULL until the topic and sequence number are assigned.
CREATE FUNCTION video_drive_path(p_video_id bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT channel_drive_path(v.channel_id) || '/Daily-Production/' || to_char(v.production_date, 'YYYY-MM-DD')
         || '/video-' || lpad(v.sequence_no::text, 3, '0') || '-' || topic_slug(t.title)
    FROM videos v JOIN topics t ON t.id = v.topic_id
   WHERE v.id = p_video_id AND v.sequence_no IS NOT NULL
$$;

-- Working copy: /work/<channel-slug>/<YYYY-MM-DD>/video-NNN-<topic-slug> (plan.md §4).
CREATE FUNCTION video_work_dir(p_video_id bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT coalesce(v.work_dir,
         '/work/' || c.slug || '/' || to_char(v.production_date, 'YYYY-MM-DD')
         || '/video-' || lpad(v.sequence_no::text, 3, '0') || '-' || topic_slug(t.title))
    FROM videos v JOIN channels c ON c.id = v.channel_id JOIN topics t ON t.id = v.topic_id
   WHERE v.id = p_video_id AND v.sequence_no IS NOT NULL
$$;

-- Classifies a folder path requested by a channel: 'own' (inside the channel's tree), 'ancestor'
-- (YouTube-Automation or Channels, owned by _global), or NULL when the channel may not touch it.
CREATE FUNCTION drive_path_access(p_channel_id bigint, p_path text) RETURNS text
LANGUAGE plpgsql STABLE AS $$
DECLARE
  base text := channel_drive_path(p_channel_id);
BEGIN
  IF base IS NULL OR p_path IS NULL
     OR p_path !~ '^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$' OR p_path ~ '(^|/)\.\.?(/|$)' THEN
    RETURN NULL;
  END IF;
  IF p_path IN ('YouTube-Automation', 'Channels') THEN
    RETURN 'ancestor';
  END IF;
  IF p_path = base OR p_path LIKE base || '/%' THEN
    RETURN 'own';
  END IF;
  RETURN NULL;
END;
$$;

-- migrate:down
DROP FUNCTION IF EXISTS drive_path_access(bigint, text);
DROP FUNCTION IF EXISTS video_work_dir(bigint);
DROP FUNCTION IF EXISTS video_drive_path(bigint);
DROP FUNCTION IF EXISTS channel_drive_path(bigint);
ALTER TABLE channels DROP CONSTRAINT IF EXISTS channels_display_name_usable;
DROP INDEX IF EXISTS channels_drive_name;
DROP FUNCTION IF EXISTS topic_slug(text);
DROP FUNCTION IF EXISTS drive_name(text);
