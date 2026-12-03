# Today in Chile

The English podcast in Chile Morning's **Listen** view. Chris hosts; the guest
voice is selected for each episode. Matilda is the guest in the first episode.
The site and its News, Events, Music, and Saved features keep their existing names.

To publish an episode, place its final MP3 in this directory and append its
metadata to `episodes.json`, then run `python3 generate_index.py` from the repo
root. Commit the assets, manifest, and generated `index.html` together. This
does not enable any schedule. Verify the deployed Listen view and MP3 afterward.

Manifest format (timestamps are seconds measured against the final MP3):

```json
{
  "episodes": [
    {
      "id": "2026-12-03-the-wait-for-work",
      "title": "The Wait for Work",
      "date": "2026-12-03",
      "language": "en",
      "duration_seconds": 1020.2,
      "audio": "podcasts/2026-12-03-the-wait-for-work.mp3",
      "description": "A short description grounded in this episode's reporting.",
      "host": "Chris",
      "guest": "Matilda",
      "chapters": [{"title": "The promise", "start": 0}],
      "transcript": [{"speaker": "Chris", "text": "Opening words.", "start": 0}],
      "sources": [{"title": "Reporting source", "url": "https://example.com/source"}],
      "credits": "Voice and music attribution, with license URLs where required."
    }
  ]
}
```

`id`, `title`, `date`, `duration_seconds`, and `audio` are required. The player
embeds this metadata at build time; it does not depend on a runtime fetch or a
third-party audio player. Audio must be a local path inside `podcasts/`. Sources
must use HTTP/HTTPS. Newest dates appear first. Source links and transcript text
are escaped rather than interpreted as markup.

The native audio player supports browser speed/seek controls. Chapter and
transcript buttons seek without starting playback. Navigating to Articles or
Saved keeps playback running and exposes a small return/pause bar. Position and
speed are saved per episode in local browser storage; returning does not autoplay.
`#listen` opens the podcast tab directly.

Keep voice identities honest and use only music with appropriate rights. Include
the actual reporting date, linked sources, complete transcript, measured duration,
and any required music attribution before publication.

Casting policy: Chris remains the host. Choose a different guest voice from the
previous production date, record the chosen voice in that episode’s metadata,
and write the guest role to suit the story. Returning guests may appear on
later dates. Do not invent professional credentials or imply a published
interview was conducted by this show. Keep casting decisions separate from
scheduling; daily automation remains off until explicitly enabled.
