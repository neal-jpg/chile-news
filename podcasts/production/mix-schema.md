# Narrative mixer recipe

`mix.py` takes the reviewed script, the portable producer’s aligned performances, and accepted music files. It mixes existing audio locally. It does not call a generation service, choose music, impersonate a source speaker, publish an episode, trim silence or breaths, or stretch time.

Use Python 3.9 or later with `numpy`, `scipy`, and `soundfile`, plus `ffmpeg` and `ffprobe` on `PATH`. On this workspace the prepared interpreter is `work/audio-env/bin/python` from the workspace root. The recipe has no account credentials and makes no network requests.

## Workflow

1. Finish reporting, source checks, cast selection, the script, and performance review. The portable producer writes aligned clips and `manifest.json`. Keep any authentic archival turn out of every synthesis request, including context. Its provenance and quotation/rights review belong to the producer and review workflow.
2. Audition the accepted instrumental assets. Put their actual local paths in `manifest.music.assets` (the producer copies `script.music` to that field). Author `script.music_cues` against the reviewed words. Check the source offsets against the accepted recordings; the mixer never substitutes an older recording or moves an offset to make it fit.
3. Review meaningful pauses in context, including the space already inside the performed clips. Set intentional added gaps in the script. They are editorial decisions, never a way to reach runtime.
4. Run the pure planner tests when changing this code; they do not decode or render media:

   ```sh
   python podcasts/production/mix.py --self-test
   ```

5. After the current study/review gate and only when the script, voices and music are ready, make the local review mix:

   ```sh
   python podcasts/production/mix.py \
     --manifest /absolute/path/to/run/manifest.json \
     --output /absolute/path/to/outputs/today-in-chile-2026-12-03-v3.mp3 \
     --receipt /absolute/path/to/run/final.json
   ```

   The example command assumes the Chile Morning repository is the current directory. All three flags accept absolute paths. `--manifest` is required. The default output is `outputs/today-in-chile-2026-12-03-v3.mp3` below the current directory. The default receipt is `final.json` beside the manifest. Supply explicit output and receipt paths for every future date. The VTT uses the MP3 path with a `.vtt` extension.

6. Run the portable producer’s `validate-final` against the script, receipt and MP3. Audition the complete output and the local scene transitions. Verify facts and pronunciation, archive context if used, music taste and intelligibility, purposeful pauses, playback, and caption timing. The mixer’s technical checks do not establish narrative quality. Continue through the existing publication/review workflow only after that review; this program never publishes.

## Manifest

The producer supplies this shape. File paths resolve relative to the manifest directory unless absolute. A script path supplied as an absolute path is preferred.

```json
{
  "script": "/absolute/path/to/reviewed-script.json",
  "segments": [
    {
      "id": "full-en-001",
      "speaker": "host",
      "text": "The exact reviewed words.",
      "audio_path": "clips/full-en-001.wav",
      "voice_id": "the-reviewed-voice-id",
      "words": [
        {"word": "The", "start": 0.03, "end": 0.15}
      ]
    }
  ],
  "cast": {"host": "Chris", "guest": "Roger"},
  "credits": {
    "voices": "Chris and Roger, synthetic voices performed with ElevenLabs.",
    "music": "The actual asset and license credit.",
    "music_provider": "The actual provider"
  },
  "music": {
    "assets": {
      "theme": "/absolute/path/to/accepted-theme.mp3",
      "movement": "/absolute/path/to/accepted-movement.mp3",
      "constraint": "/absolute/path/to/accepted-constraint.mp3"
    }
  }
}
```

The listed words are a shortened illustration; production word times describe the complete clip in local seconds, not the original provider batch clock. Words are optional. IDs, order, speakers and text must exactly match the script. A supplied cast name or voice ID must match the script. The final receipt includes the script’s complete cast, not a hardcoded host/guest pair.

An authentic source recording uses `kind: "archive"`, `voice_id: null`, and its real audio file. Its script turn or character must also be archival. It remains the original recording: the mixer never synthesizes it, downmixes its channels, or applies the synthetic-speech high-pass filter. It receives a static level adjustment and 4-millisecond boundary fades, just as an editor may level actual tape. Keep its verified provenance, original-language transcript, attribution and rights/context review in the portable producer’s archive fields. The final receipt hashes its actual file alongside every other speech source.

## Script timing

The script retains its normal `date`, `language`, `title`, `podcast_title`, `characters`, `segments`, `sources`, and optional `chapters` fields. These additional settings are optional:

```json
{
  "production": {
    "intro_clear_seconds": 4,
    "tail_seconds": 8
  },
  "banter_segment_ids": ["full-en-002", "full-en-003"],
  "segments": [
    {
      "id": "full-en-018",
      "speaker": "host",
      "text": "That is a starting date. It is not a payday.",
      "gap_after_seconds": 3.2,
      "gap_purpose": "Let the changed meaning of the date register before the next question."
    }
  ]
}
```

The illustration omits the other required script fields and turns. A default opening lead is four seconds; a default closing tail is eight seconds. These establish the performed timeline; their music must still be authored in the cue sheet. Set either to zero when the story starts or finishes dry. The final tail replaces the final turn’s handoff gap rather than adding another hidden gap.

Ordinary appended handoffs vary from 0.12 to 0.22 seconds. Script `gap_after_seconds` overrides a copied manifest value. Valid appended gaps are 0–10 seconds; an intentional gap over 0.4 seconds also requires a nonempty `gap_purpose`. This check asks the editor to state the pause’s job; it never inserts a fixed dramatic pause. The performances’ existing silence, overlaps within a clip, pacing and breaths remain untouched. Negative gaps or inter-turn overlaps are unsupported.

If `banter_segment_ids` is provided, the receipt reports its actual elapsed length and whether it happens to be 5–8 seconds. That observation cannot fail a mix or change its timing. The same applies to descriptive music/dry percentages. No cue count or music quota is imposed.

## Music cue sheet

Use any number of non-overlapping cues, including zero. Asset names are keys in `manifest.music.assets`; they are not limited to the three example names. A cue may cover part of a sentence, several exchanges, an intentional clear pause, or the closing sequence.

```json
{
  "music_cues": [
    {
      "id": "identity",
      "asset": "theme",
      "start": {"absolute_seconds": 0},
      "end": {"segment_id": "full-en-001", "phrase": "It's Thursday", "edge": "start"},
      "source_offset_seconds": 10,
      "level_db": -20,
      "gain_nodes_db": [[0, -10], [3.7, -10], [5.0, -22], [22, -21]],
      "fade_in_seconds": 0.4,
      "fade_out_seconds": 3,
      "purpose": "Establish the identity, then make room for the question and date."
    },
    {
      "id": "the-date-changes-meaning",
      "asset": "movement",
      "start": {"segment_id": "full-en-016", "phrase": "the next step", "edge": "start"},
      "end": {"segment_id": "full-en-019", "phrase": "the paycheck", "edge": "start", "offset_seconds": -0.1},
      "source_offset_seconds": 45,
      "level_db": -21,
      "fade_in_seconds": 2,
      "fade_out_seconds": 3,
      "purpose": "Carry the developing timetable across the exchanges, then leave the clarification dry."
    },
    {
      "id": "return-to-the-person",
      "asset": "theme",
      "start": {"segment_id": "full-en-060", "edge": "end", "offset_seconds": -3},
      "end": {"episode_end": true},
      "source_offset_seconds": 100,
      "level_db": -23,
      "fade_in_seconds": 3,
      "fade_out_seconds": 4,
      "purpose": "Return the opening motif with a different understanding, leaving the outcome open."
    }
  ]
}
```

These are schema examples, not a cue plan to copy: the IDs, phrases, node times, source offsets and music must fit the day’s real script and assets. In particular, every relative gain-node time must lie within the actual resolved cue duration. Set the broad ride after the performances exist, rather than copying a node at an arbitrary clock. Omit `gain_nodes_db` to use a constant intended level plus the explicit entry/exit fades.

Each anchor selects exactly one of:

- `segment_id`, optionally `phrase`, `edge`, `occurrence`, and `offset_seconds`;
- `absolute_seconds`, optionally `offset_seconds`;
- `episode_end: true`, optionally `offset_seconds`.

`edge` defaults to `start`. Without a phrase, it selects the performed segment’s start or end. With a phrase, it selects the start of its first word or end of its last word. Phrase matching ignores case and punctuation while preserving language/accents. If a phrase occurs more than once in that segment, supply `occurrence: 1`, `2`, etc. A missing phrase stops the run. A repeated phrase without an occurrence stops the run instead of silently choosing the wrong moment.

Word alignment resolves a phrase when matching timestamps exist. Otherwise the anchor uses the phrase’s proportional position within the actual clip, records that method, and adds a listening-review warning. It does not call external ASR or claim approximate timing is exact. All anchors resolve after the performed timeline exists. Offsets may be positive or negative but must remain inside the episode.

`source_offset_seconds` is a position in the accepted music file. The entire continuous excerpt must fit. The mixer neither slides it to an earlier source section nor loops automatically. Set `allow_loop: true` only after an editorial decision that repeating that region works. An explicitly repeated region uses a short equal-power crossfade; its use is recorded. The available source region must be at least two seconds. Fresh file reads and source hashes prevent an earlier rejected palette from being substituted through a cache.

`level_db` defaults to -20 dB relative to the reference active voice RMS of 0.10. Thus -20 gives intended music RMS 0.010; -24 gives approximately 0.00631; -10 gives approximately 0.03162. Normal beds often begin around -18 to -24; a clear musical passage may sit around -8 to -12. These are starting points for listening, not enforced editorial targets. The accepted recording’s dynamics remain in the excerpt. No pitch, tempo, EQ, mood transformation, breath gating or word-by-word sidechain is applied to music.

`gain_nodes_db` is a time-ordered list of `[seconds_from_cue_start, dB_relative_to_reference_voice]`. The mixer interpolates their amplitudes and applies the broad entry/exit fades on top. First/last values are held to the cue boundary when a node does not touch it. Nodes require strictly increasing times and finite dB values; -120 to +24 is only a numeric safety range, not a taste rule. Raised-cosine fades default to two and three seconds; either can be zero. The cue’s final sample reaches zero when its exit fade is nonzero. Plan an audible lift into a meaningful pause with nodes; the mixer will not detect a pause and invent one.

Cues cannot overlap in this version. To move between assets, author the first exit and the next entry explicitly. There is no required cue count, maximum cue duration, required dry percentage, mandatory middle bridge, or automatic cut when a number is spoken. Each cue requires a nonempty `purpose`.

## Master and receipt

The actual performed episode must last 900–1200 seconds before encoding and after MP3 encoding. That requirement is independent of banter or music metrics. Failure asks for a substantive edit or new performance; the mixer never stretches speech or adds runtime padding.

Synthetic voices receive a 65 Hz high-pass filter, a single static gain per character, and 4 ms clip-boundary fades. Static levelling aims for active RMS 0.10, with at most 6 dB of gain and peak protection. Within-performance dynamics and genuine breaths remain intact. Archive clips retain their own stereo image and have their own level groups. All source durations, gains, original file hashes and the final timeline are recorded.

The stereo master uses two-pass FFmpeg `loudnorm` targeting -16 LUFS and -1.5 dBTP. Its LRA setting of 50 avoids imposing a separate small dynamic-range target; the peak target can still require normalization to protect peaks. The final MP3 is 44.1 kHz stereo at 160 kbps, with the actual show title, episode title, cast and supplied credits, plus chapter metadata. A composer field is written only when the actual credit supplies one. Credits must identify the actual music provider/asset and terms; technical metadata is no substitute for the rights review.

The completed receipt includes the exact encoded duration from FFprobe, script/manifest/audio hashes, cast, credits, source hashes, segments with real times and local word alignment, chapters, resolved music cues and gain rides, source offsets, normalization measurements, static voice gains, descriptive metrics and review warnings. Its segment text/order/speakers, cast/voice IDs and duration match the portable `produce.py validate-final` contract. Inputs are rehashed before installing the result; a changed script, manifest or audio file stops replacement.

The VTT preserves script punctuation and uses character names as voice labels. Complete matching word alignment makes readable captions of up to about twelve words/six seconds. Missing or mismatched alignment uses a turn-timed caption, which should be checked in review. It never invents exact word timing.

The MP3, VTT and receipt are prepared before installation and each is replaced atomically, with the receipt installed last as the completion marker. Keep prior dated production files and complete review receipts through the existing publication workflow. This mixer does not alter the website, schedule automation, or publish media.
