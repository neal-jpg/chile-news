# Chile Morning

For briefing research, content, canonical HTML/CSS/JavaScript, and source rules,
read `CLAUDE.md`. It remains the original editorial and design specification;
its filename does not restrict which assistant can maintain this project.

Preserve existing edition URLs, background pages, the three tabs, and the
`chileMorningSaved` browser storage key. Do not edit archived editions to update
their facts. Create a new dated digest and run `python3 generate_index.py`.

As of the December 3, 2026 restoration, production is manual. The user requested
English and Spanish podcast pilots for review before daily automation is enabled.
No recurring production or improvement schedule has been configured by this
restoration. An existing push-triggered publisher is not a daily producer.

New reporting must carry actual source links and a clear reference date. Verify
that an edition reached the live GitHub Pages site after publishing. Keep
editorial publication separate from changes to application or workflow code.

## Listen

The user approved a third bottom navigation view, **Listen**, for the English
podcast **Today in Chile**. The website remains **Chile Morning**. Chris is the
regular host; each episode supplies its own guest name/voice (Matilda for the
first episode). Do not invent real newsroom employment or interview credentials.

`generate_index.py` adds the current Listen library to the latest app shell via
`podcast_ui.py`, `podcasts/listen.css`, and `podcasts/listen.js`. Dated briefing
files stay unchanged. Podcast audio and episode metadata live in `podcasts/`;
see `podcasts/README.md`. Run the generator after an episode or player update.
The publication build fails if a listed MP3 is missing. The Listen UI preserves
playback within the app and saves progress under `chileMorningPlayback`; keep
the separate `chileMorningSaved` key and the existing Saved behavior intact.

Podcast publication is manual. A rotating guest field is not a daily automation;
do not enable recurring generation or publication without the user's request.
