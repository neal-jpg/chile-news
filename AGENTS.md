# Chile Morning

For briefing research, content, canonical HTML/CSS/JavaScript, and source rules,
read `CLAUDE.md`. It remains the original editorial and design specification;
its filename does not restrict which assistant can maintain this project.

Preserve existing edition URLs, background pages, the three tabs, and the
`chileMorningSaved` browser storage key. Do not edit archived editions to update
their facts. Create a new dated digest and run `python3 generate_index.py`.

The December 3, 2026 restoration began with manual pilots. The user has now
authorized a fresh English **Today in Chile** episode every day and publication
to Listen. Spanish remains paused. The existing push-triggered publisher is
not a daily producer; the Codex daily automation is managed separately.

New reporting must carry actual source links and a clear reference date. Verify
that an edition reached the live GitHub Pages site after publishing. Keep
editorial publication separate from changes to application or workflow code.

## Listen

The user approved a third bottom navigation view, **Listen**, for the English
podcast **Today in Chile**. The website remains **Chile Morning**. Chris is the
regular host. Each production date must use a different actual guest voice ID
from the previous production date. **Matilda is permanently retired**, including
ElevenLabs voice `XrExE9yKIg1WjnnlVkGX`; do not reuse her under another name.
Read `podcasts/production-policy.json` and `podcasts/README.md` before production.
Do not invent real newsroom employment or interview credentials.

`generate_index.py` adds the current Listen library to the latest app shell via
`podcast_ui.py`, `podcasts/listen.css`, and `podcasts/listen.js`. Dated briefing
files stay unchanged. Podcast audio and episode metadata live in `podcasts/`;
see `podcasts/README.md`. Run the generator after an episode or player update.
Publication checks verify the audio before updating the library. New daily MP3s
use this repository’s Release assets; legacy local media remains supported.
The Listen UI preserves
playback within the app and saves progress under `chileMorningPlayback`; keep
the separate `chileMorningSaved` key and the existing Saved behavior intact.

The user explicitly requested daily production and publication. Use the native
Codex automation rather than adding cron jobs or GitHub schedules. Confirm its
actual state through the automation tool before reporting a schedule as active.
Read recent production reviews and user feedback before each episode. Several
story-led music beds, clear music pauses and natural interaction are required;
there is no fixed cue quota or minimum dry percentage. Keep the reporting honest
and preserve meaningful breaths. Follow the final review and publication recipe
in `podcasts/README.md`; do not publish an unreviewed or unfinished render.
