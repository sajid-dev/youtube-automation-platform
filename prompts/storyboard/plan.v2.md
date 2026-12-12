Plan the scenes for a {{format_label}} ({{orientation}}) on the YouTube channel "{{channel_name}}".
The visuals are AI-generated images, a few short AI video clips, and simple camera motion; nobody
appears on camera.

Narration (the checked script; use it word for word):
{{script_text}}

Split the narration into {{scene_range}} scenes in order. Every word of the narration must appear in
exactly one scene's `narration`, unchanged and in order, with nothing added or left out.

For each scene give:
- `visual_type`: "clip" only for high-value moments (the opening hook or a key moment), at most
  {{clip_limit}} clip scenes in total; every other scene is "image".
- `visual_prompt`: one concrete picture description for an image generator, matching the channel's
  look. No text or letters in the picture, no real identifiable people, no brands or logos.
- `motion` for images: zoom_in, zoom_out, pan_left, pan_right or none.
- `onscreen_text`: a short label (at most 6 words) when it helps understanding, otherwise null.
- `framing` (for example close-up, medium, wide, overhead) and `transition` (cut or fade).

Also give the channel's visual `style`: a palette of 3-5 hex colours and a one-sentence look that
every scene follows. Channel style notes: {{style_notes}}

Rules this channel learned from earlier violations. Follow every one ("none" means there are none):
{{lessons}}
