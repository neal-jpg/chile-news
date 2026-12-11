# Today in Chile

The English podcast in Chile Morning’s **Listen** view. The app remains **Chile
Morning**. Chris is the recurring host. A different guest **voice ID** is selected
for each production date; returning guests may appear after other guests.
**Matilda is permanently retired and must never be selected or rendered again.**
Renaming her character does not make that voice eligible.

The user authorized daily English production and publication on December 3,
2026. The default start is **07:00 America/Santiago**. The actual recurring task
is managed through Codex’s native automation controls, not a repository cron job.
These tools do not create, alter, or claim to enable that schedule.

## Production policy and casting

Read `production-policy.json`, `production/story-guide.md` (the maintained story
and sound-editing guide), and recent `production/reviews/*.json` before each
episode. The policy pins Chris’s voice, bans Matilda by ID and name, lists the
current guest pool, and records the user’s production preferences. Select with:

```sh
python3 podcasts/production/produce.py select-cast --date YYYY-MM-DD
```

The selector excludes the previous production date’s voice, retired voices,
inactive/unapproved candidates, and Chris. It stops clearly when no suitable
guest is available. Audition the actual performance: a catalog label does not
prove that a delivery sounds natural. Reject poor material and redo it; do not
silently fall back to Matilda, a stiff voice, or unsuitable music.

## Daily editorial and audio workflow

Before the first paid request, record available space on the project volume and
confirm it covers the expected raw responses, decoded clips, masters and retained
review evidence. Write and re-read a small run receipt. Recheck if headroom becomes
tight. If space is insufficient or a write fails, stop dispatching paid requests
and preserve validated caches, recordings, requests and reviewed alignment. Resume
from validated outputs after space is available; remove only identified disposable
caches when cleanup is needed.

1. Research the day’s most important Chilean story from current, attributable
   sources. Frame it for an American living in Chile. Build one story with human
   stakes, discoveries and complications, rather than a list of facts.
2. Write a 15–20 minute English script with Chris and the chosen guest. Keep
   questions responsive to the previous answer. Attribute reported details; do
   not invent interviews, scenes, credentials or field audio. No spoken synthetic
   disclaimer is needed; keep honest production credits in the notes.
3. Edit music and pauses with the story. Several cues may support different
   narrative turns. Choose tone, entry, breath, development and exit deliberately.
   There is no fixed cue count or dry-percentage requirement. Do not manufacture
   an emotion the reporting has not earned.
4. Verify the script and render contextual dialogue using the official ElevenLabs
   CLI’s existing secure login. Resolve it from `--cli`, `ELEVENLABS_CLI`, or
   `PATH`; never read, export, print or commit credentials or Keychain secrets.
5. Mix with verified licensed music. Envato access may expire; an existing palette
   is usable only when its rights and suitability are verified. Keep raw music
   outside this public repository. Check actual voices, pauses, tonal fit, names,
   figures, dates, full duration, and transcript against the final audio.
6. Upload the reviewed MP3 as a GitHub Release asset, verify it, prepare the
   episode, regenerate the app, verify locally, commit the reviewed metadata and
   captions, and publish. Verify the deployed Listen view and seekable MP3.
   Failed production must leave the previous episode usable.
7. Record concrete findings and next-episode actions in the day’s review; read
   them before the next run. Improve scripts, casting and production parameters.
   Daily learning is not permission for unrelated app-code experiments.

The portable production stages are:

```sh
python3 podcasts/production/produce.py validate-script --script /path/script.json
python3 podcasts/production/produce.py render --script /path/script.json \
  --work-dir /path/work/YYYY-MM-DD --requests-only
python3 podcasts/production/produce.py validate-final --script /path/script.json \
  --final /path/final.json --audio /path/final.mp3
python3 podcasts/production/produce.py prepare-publication --script /path/script.json \
  --final /path/final.json --audio /path/final.mp3 --captions /path/final.vtt \
  --review /path/review.json --dry-run \
  --audio-url https://github.com/neal-jpg/chile-news/releases/download/TAG/episode.mp3
```

Use Python 3.9+ and FFprobe, plus the environment containing SoundFile for
`render`. Rendering makes bounded requests, caches by payload hash, keeps adjacent
dialogue as context, and extracts aligned turns. `--requests-only` prepares
without network access; `--prepare-only` rebuilds alignment from completed files.
The resulting `manifest.json` is input to the current story-driven mixer; this
helper does not compose or dictate the creative mix.

### Temporary streaming recovery in this workspace

The December 6 buffered dialogue requests failed before returning complete audio;
the existing secure login worked with the official streaming endpoint on December
7. The current bare `produce.py render` command still uses the buffered endpoint.
Until a separately tested portable integration replaces it, use the validated
local adapter for generation. Do not retry the buffered route as a fallback.

Run these stages from this repository, with a new day's reviewed script and an
absolute run directory. The local adapter is
`../episode-runs/2026-12-07/render_stream.py`, SHA256
`6d419faeef2604003da44140551e9a31c448c8dbbeffdf00a66bc44eac816505`.
Stop if it is missing or its hash differs. It is a workspace recovery artifact,
not a dependency included in this public repository.

```sh
../audio-env/bin/python podcasts/production/produce.py render \
  --script /absolute/path/script.json --work-dir /absolute/path/run --requests-only
../audio-env/bin/python ../episode-runs/2026-12-07/render_stream.py \
  --work-dir /absolute/path/run --cli ../elevenlabs-cli/node_modules/.bin/elevenlabs \
  --workers 1 --limit 1
```

Review that representative opening performance before continuing. Then run the
same adapter command without `--limit 1`; validated completed batches are reused.
Use one process per run directory. The adapter stops after a failed request and
retains diagnostic events; do not turn a partial result into a completion marker
or dispatch paid retries without diagnosis. Initial alignment, after all batches
complete, uses `produce.py render --prepare-only` with the same script/run paths.
This makes no provider call. Existing reviewed alignment remains protected as
described below. Transport checks do not approve speech, crop boundaries, music
or publication. Keep the usual final review and publication gates.

Provider alignment is a starting point for editing. If a turn appears to lose
its final word, compare the uncut request recording with both adjacent clips
before regenerating speech. Preserve complete words on each side of an authored
pause; a transcript match alone cannot establish correct cut points. Record the
source hash, reviewed crop boundaries and corrected word times privately.

An existing manifest with `boundary_correction` on any segment, or a top-level
`reviewed_alignment` marker, is protected from `render` and `--prepare-only`
rebuilding. Marker presence protects it even when the value is empty. Keep using
the reviewed manifest for mixing and publication. `--requests-only` can still
prepare payloads without changing its clips or alignment. Only use
`--replace-alignment` when deliberately discarding the reviewed corrections;
then inspect the rebuilt boundaries and renew the audio review. This is an
internal editing choice, not a request for new user permission. Ordinary
unmarked alignment resumes retain their existing behavior.

Remove `--dry-run` after reviewing the proposed publication. This prepares assets,
`episodes.json`, and a review record; it does not commit or push. Then run
`python3 generate_index.py`, verify, commit, publish, and verify live. Keep
app/workflow-code changes in a separate reviewed commit.

If a run fails after preparing files or pushing, resume that prepared publication
and verify its deployment. Do not render and charge for a second episode, or
mistake a locally prepared library entry for a verified live episode. The review
starts with `publication_stage: prepared`; record the deployed commit, URL and
verification result once they have actually been checked.

## Audio hosting for daily episodes

New MP3s are hosted as **Release assets in this same repository**, not accumulated
inside the GitHub Pages tree. Pages has a 1 GB published-site limit; roughly
18 MB daily episodes would exhaust that quickly. Existing local episodes remain
playable. [GitHub Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)

GitHub documents up to 1,000 assets per Release and a strict under-2-GiB limit
per asset, with no stated total Release-size or Release-bandwidth limit. Use a
dated tag and a unique revision tag when replacing a cut. This is separate from
the Pages quota. [Release limits](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)

After the final audio and review are complete, create a public Release with the
reviewed notes and MP3, using the existing authenticated GitHub account:

```sh
gh release create TAG /path/episode.mp3 --repo neal-jpg/chile-news \
  --target REVIEWED_COMMIT --title "Today in Chile · YYYY-MM-DD" \
  --notes-file /path/release-notes.txt
python3 podcasts/production/produce.py verify-release-audio --audio /path/episode.mp3 \
  --audio-url https://github.com/neal-jpg/chile-news/releases/download/TAG/episode.mp3
```

Use the full 40-character commit SHA for `--target` after pushing that commit.
GitHub rejected an abbreviated SHA during the December 3 publication.

On a retry, inspect the existing tag and asset first; do not create duplicate
Releases or overwrite a verified historical asset. Upload and verify the media
**before** publishing an app manifest that points to it. The publication helper
requires GitHub’s asset SHA256/size to match the reviewed local MP3, plus matching
public bytes and HTTP 206 Range support for seeking. The saved review records
that verification. [GitHub asset digests](https://github.blog/changelog/2025-06-03-releases-now-expose-digests-for-release-assets/)

Only query-free HTTPS URLs matching
`https://github.com/neal-jpg/chile-news/releases/download/<tag>/<file>.mp3` are
accepted. Other repositories, external audio hosts, credentials in URLs, signed
query strings and arbitrary redirects are rejected. Do not store temporary
redirect URLs in the manifest. `prepare-publication --audio-url ...` keeps the
MP3 out of Pages; small captions and transcript metadata stay in the app. The
explicit `--local-audio` fallback is limited to a same-day revision of an existing
legacy local entry and is not the default for new daily episodes.

## Publication checks and revisions

The helper rejects duplicate production dates, a changed host, retired or
unapproved guests, repeated guest voices on successive dates, unresolved sources,
script/final mismatches, invalid transcript times, and actual audio outside
900–1200 seconds. Do not meet duration by padding silence or stretching speech.

An explicitly requested replacement on the **current Santiago date** requires
`--allow-revision` on validation/render/publication. It gets a new revision ID
and media filename, replacing that date’s library entry while preserving old
media and dated news files. A new ID prevents resuming the replacement at a
position saved for the rejected cut.

Publication requires an internal review receipt tied to the exact files:

```json
{
  "script_sha256": "SHA256 of reviewed script",
  "audio_sha256": "SHA256 of reviewed MP3",
  "reviewed_at": "ISO timestamp with timezone",
  "approved": true,
  "reporting_verified": true,
  "story_edit_verified": true,
  "voices_reviewed": true,
  "music_rights_verified": true,
  "music_timing_reviewed": true,
  "speech_verified": true,
  "findings": {"story": "Specific findings", "music": "Specific findings"},
  "next_episode_actions": ["A concrete improvement to carry forward"]
}
```

This is a production record, not a new user permission request. Mark checks true
only after doing the work. Include the review in the publication commit; it is
the durable learning history for later runs.

## Genuine archival recordings

Optional source speakers are separate from Chris and the guest. Add a character
such as `archive_rau` with `name`, `kind: "archive"`, and `voice_id: null`. Its
turn keeps the original-language quotation and uses this structure:

```json
{
  "id": "archive-001",
  "speaker": "archive_rau",
  "kind": "archive",
  "text": "The exact verified original-language words",
  "language": "es",
  "recorded_audio_path": "/path/to/verified-excerpt.wav",
  "audio_sha256": "SHA256 of the excerpt",
  "source_url": "https://official.example/original-report",
  "source_ids": ["S17"],
  "source_proof": {"path": "/path/to/evidence.json", "sha256": "SHA256 of evidence JSON"}
}
```

`audio_path` is accepted as an alias for `recorded_audio_path`. The provenance
JSON must document the source URL (`source_url`, `source_page` or `source_media`),
audio hash (`audio_sha256` or a `files_sha256` entry), and matching transcript
(`transcript`, `spanish_quote` or `text`). Relative paths resolve beside the script.
Optional `word_timestamps` are clip-local. Source audio and provenance are checked
again when alignment is prepared.

Archive turns split the synthesized dialogue into separate runs: neither their
text nor their source speaker enters any ElevenLabs request, even as context.
The verified local recording returns to its original script position. The
published transcript labels the source speaker as an archival recording. Review
its original context, attribution, quotation length and rights, then add
`archival_verified: true` to the final review receipt. Do not distribute raw
source recordings or present archival audio as a new interview.

## Listen library

`episodes.json` is embedded at build time. Episode fields are `id`, `title`, ISO
`date`, `revision`, `language`, measured `duration_seconds`, trusted Release or legacy local `audio`,
`description`, `host`, `host_voice_id`, `guest`, `guest_voice_id`, `chapters`
(`title`, `start`), `transcript` (`speaker`, `text`, `start`), linked `sources`,
and production/music `credits`. Captions and legacy local audio belong in
`podcasts/`; source links use actual HTTP/HTTPS URLs. Transcript text is escaped,
not interpreted as HTML.

The native player supports seeking and speed controls. Chapter/transcript
buttons seek without autoplay. Reading Articles or Saved keeps audio running
with a small return/pause bar. Progress uses `chileMorningPlayback`; bookmarks
retain `chileMorningSaved`. `#listen` opens the podcast directly.
