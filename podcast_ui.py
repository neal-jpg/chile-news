"""Add the current podcast library to the live app without changing dated digests."""

from datetime import date
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from podcasts.production.audio_hosting import release_asset_parts


HERE = Path(__file__).resolve().parent


def _text(value):
    return escape(str(value), quote=True)


def _clock(seconds):
    seconds = max(0, int(float(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _local_asset(value):
    value = str(value)
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or urlsplit(value).scheme:
        raise ValueError("Podcast assets must be local paths inside the site")
    if not value.startswith("podcasts/"):
        raise ValueError("Podcast assets belong in podcasts/")
    return _text(value)


def _audio_asset(value):
    value = str(value)
    if urlsplit(value).scheme:
        if release_asset_parts(value) is None:
            raise ValueError("External podcast audio must be an MP3 Release asset from neal-jpg/chile-news")
        return _text(value), True
    return _local_asset(value), False


def _refresh_schedule_notice(content):
    """Update live app chrome; the dated briefing text remains an untouched input."""
    policy = HERE / "podcasts" / "production-policy.json"
    clock = json.loads(policy.read_text(encoding="utf-8")).get("daily_start_local", "07:00") if policy.exists() else "07:00"
    hour, minute = (int(part) for part in clock.split(":"))
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("Podcast production time must be a valid local HH:MM")
    start = f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"
    notice = f"Daily podcast production starts at {start} · Santiago."
    old = "One-off restored edition · Daily automation is not enabled."
    return re.sub(r"<footer\b[^>]*>.*?</footer>", lambda match: match[0].replace(old, notice), content, flags=re.S)


def _episode(episode):
    identifier = str(episode["id"])
    if not re.fullmatch(r"[A-Za-z0-9-]+", identifier):
        raise ValueError("Podcast episode ID must use letters, numbers and hyphens")
    day = date.fromisoformat(episode["date"])
    title = _text(episode["title"])
    audio, remote_audio = _audio_asset(episode["audio"])
    duration = float(episode.get("duration_seconds", 0))
    if duration <= 0:
        raise ValueError("Published podcast episodes need their measured duration")
    if not remote_audio and not (HERE / episode["audio"]).is_file():
        raise ValueError("Podcast audio is missing: " + episode["audio"])
    host = _text(episode.get("host", "Chris"))
    guest = _text(episode.get("guest", ""))
    people = f"Hosted by {host}" + (f" · With {guest}" if guest else "")
    chapters = []
    for chapter in episode.get("chapters", []):
        start = float(chapter["start"])
        if not 0 <= start < duration:
            raise ValueError("Podcast chapter starts outside the audio")
        chapters.append(
            f'<button class="listen-chapter" type="button" data-listen-time="{start:g}" '
            f'aria-label="Move to {_text(chapter["title"])} at {_clock(start)}">'
            f'<span>{_clock(start)}</span>{_text(chapter["title"])}</button>'
        )
    transcript = []
    for turn in episode.get("transcript", []):
        start = float(turn.get("start", 0))
        if not 0 <= start < duration:
            raise ValueError("Podcast transcript starts outside the audio")
        transcript.append(
            f'<p><button type="button" class="listen-timestamp" data-listen-time="{start:g}" '
            f'aria-label="Move to {_clock(start)}">{_clock(start)}</button> '
            f'<b>{_text(turn["speaker"])}</b> {_text(turn["text"])}</p>'
        )
    sources = []
    for source in episode.get("sources", []):
        address = str(source["url"])
        if urlsplit(address).scheme not in ("https", "http"):
            raise ValueError("Podcast source links need an HTTP URL")
        sources.append(f'<li><a href="{_text(address)}" target="_blank" rel="noopener noreferrer">'
                       f'{_text(source["title"])}</a></li>')
    credits = episode.get("credits", "")
    if isinstance(credits, list):
        credits = " ".join(str(value) for value in credits)
    notes = ""
    if sources or credits:
        notes = '<details class="listen-details"><summary>Sources &amp; credits</summary>'
        if sources:
            notes += '<ul class="listen-sources">' + "".join(sources) + '</ul>'
        if credits:
            notes += f'<p class="listen-credits">{_text(credits)}</p>'
        notes += '</details>'
    transcript_html = ('<details class="listen-details listen-transcript"><summary>Read the transcript</summary>'
                       + "".join(transcript) + '</details>') if transcript else ""
    chapter_html = '<div class="listen-chapters" aria-label="Episode chapters">' + "".join(chapters) + '</div>' if chapters else ""
    return f'''<article class="listen-episode" data-episode="{identifier}" data-episode-title="{title}">
      <div class="listen-art" aria-hidden="true"><span>◈</span><strong>TODAY<br>IN CHILE</strong><span class="listen-art__line"></span><small>ONE STORY. A CLOSER LISTEN.</small></div>
      <div class="listen-body">
        <div class="listen-meta"><time datetime="{day.isoformat()}">{day.strftime("%B %-d, %Y")}</time><span>{_clock(duration)} · English</span></div>
        <h2 class="listen-title">{title}</h2>
        <p class="listen-people">{people}</p>
        <p class="listen-description">{_text(episode.get("description", ""))}</p>
        <audio class="listen-audio" id="listen-audio-{identifier}" controls preload="metadata" aria-label="{title}, hosted by {host}">
          <source src="{audio}" type="audio/mpeg">
          <p>Your browser cannot play this audio. <a href="{audio}">Download the episode</a>.</p>
        </audio>
        <div class="listen-tools"><span class="listen-resume" aria-live="polite"></span><a href="{audio}" download>Download MP3</a></div>
        {chapter_html}
        {transcript_html}
        {notes}
      </div>
    </article>'''


def add_listen(content):
    """Keep application chrome current while the editorial archive stays immutable."""
    content = _refresh_schedule_notice(content)
    manifest = HERE / "podcasts" / "episodes.json"
    episodes = json.loads(manifest.read_text(encoding="utf-8")).get("episodes", []) if manifest.exists() else []
    episodes = sorted(episodes, key=lambda item: item["date"], reverse=True)
    if len({episode["id"] for episode in episodes}) != len(episodes):
        raise ValueError("Podcast episode IDs must be unique")
    body = "\n".join(_episode(episode) for episode in episodes)
    if not body:
        body = '<p class="saved-empty">A closer listen to Chile.<br>The first episode will appear here when it is published.</p>'
    view = '<div class="view" data-view="listen"><div class="sec" style="margin-top:8px;">Listen</div>' + body + '</div>'
    css = (HERE / "podcasts" / "listen.css").read_text(encoding="utf-8")
    script = (HERE / "podcasts" / "listen.js").read_text(encoding="utf-8")
    button = '<button class="nav__item" data-nav="listen"><span class="nav__ico" aria-hidden="true">◖◗</span>Listen</button>\n  '
    saved_button = '<button class="nav__item" data-nav="saved">'
    if saved_button not in content or '</main>' not in content:
        raise ValueError("The latest digest needs the standard Articles/Saved app shell")
    content = content.replace('</head>', '<style>\n' + css + '\n</style>\n</head>', 1)
    content = content.replace('</main>', view + '\n</main>', 1)
    content = content.replace(saved_button, button + saved_button, 1)
    mini = '''<div class="listen-mini" id="listen-mini" hidden>
      <button class="listen-mini__open" type="button" aria-label="Open the current episode"><span>NOW PLAYING</span><b></b></button>
      <button class="listen-mini__toggle" type="button" aria-label="Pause podcast">Pause</button>
    </div>'''
    return content.replace('</body>', mini + '\n<script>\n' + script + '\n</script>\n</body>', 1)
