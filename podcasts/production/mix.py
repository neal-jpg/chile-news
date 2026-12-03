#!/usr/bin/env python3
"""Mix a reviewed narrative episode from existing performances and licensed music.

This program does not generate speech/music, trim breaths, stretch performances,
publish audio, or select editorial beats. See mix-schema.md for the input recipe.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import html
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfilt


SR = 48000
VOICE_RMS = .10
MIN_RUNTIME = 900.0
MAX_RUNTIME = 1200.0
HANDOFFS = (.12, .19, .14, .22, .16, .13, .20)
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def path_from(value, base):
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def finite(value, label):
    if isinstance(value, bool):
        raise ValueError(label + " must be a finite number, not a Boolean")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(label + " must be finite")
    return number


def token_spans(text):
    return [(unicodedata.normalize("NFKC", match.group()).casefold().replace("’", "'"),
             match.start(), match.end()) for match in WORD.finditer(text)]


def tokens(text):
    return [item[0] for item in token_spans(text)]


def matches(haystack, needle):
    return [i for i in range(len(haystack) - len(needle) + 1)
            if haystack[i:i + len(needle)] == needle]


def local_words(turn):
    """Expand punctuation-joined provider words while retaining local clip times."""
    aligned = []
    for word in turn.get("words", turn.get("word_timestamps", [])):
        parts = tokens(word.get("word", word.get("text", "")))
        if not parts:
            continue
        start, end = finite(word["start"], "word start"), finite(word["end"], "word end")
        if not 0 <= start <= end <= turn["duration"] + .15:
            raise ValueError("Word times fall outside clip: " + turn["id"])
        for i, part in enumerate(parts):
            aligned.append((part, start + (end-start)*i/len(parts),
                            min(turn["duration"], start + (end-start)*(i+1)/len(parts))))
    if any(b[1] < a[1] - .02 for a, b in zip(aligned, aligned[1:])):
        raise ValueError("Word timestamps are not in spoken order: " + turn["id"])
    return aligned


def phrase_time(turn, phrase, edge="start", occurrence=None):
    wanted, spoken = tokens(phrase), tokens(turn["text"])
    if not wanted:
        raise ValueError("A cue phrase cannot be empty")
    positions = matches(spoken, wanted)
    if not positions:
        raise ValueError(f"Cue phrase {phrase!r} is absent from {turn['id']}")
    if occurrence is None and len(positions) > 1:
        raise ValueError(f"Cue phrase {phrase!r} repeats in {turn['id']}; supply occurrence (1-based)")
    ordinal = 1 if occurrence is None else int(occurrence)
    if ordinal < 1 or ordinal > len(positions) or ordinal != (1 if occurrence is None else occurrence):
        raise ValueError("A phrase occurrence must select an existing match, starting at 1")
    aligned = local_words(turn)
    aligned_positions = matches([word[0] for word in aligned], wanted)
    if len(aligned_positions) == len(positions):
        i = aligned_positions[ordinal-1]
        local = aligned[i][1] if edge == "start" else aligned[i+len(wanted)-1][2]
        return turn["start"] + local, "word alignment"
    i = positions[ordinal-1] + (len(wanted) if edge == "end" else 0)
    return turn["start"] + turn["duration"] * i/max(1, len(spoken)), "proportional text anchor"


def resolve_anchor(anchor, by_id, episode_end):
    if not isinstance(anchor, dict):
        raise ValueError("Each cue start/end must be an anchor object")
    selectors = sum(key in anchor for key in ("absolute_seconds", "segment_id", "episode_end"))
    if selectors != 1:
        raise ValueError("An anchor needs exactly one of segment_id, absolute_seconds, episode_end")
    edge = anchor.get("edge", "start")
    if edge not in ("start", "end"):
        raise ValueError("Anchor edge must be start or end")
    if "absolute_seconds" in anchor:
        if "phrase" in anchor or "occurrence" in anchor:
            raise ValueError("A phrase requires a segment_id anchor")
        point, method = finite(anchor["absolute_seconds"], "absolute_seconds"), "absolute episode clock"
    elif "episode_end" in anchor:
        if anchor["episode_end"] is not True or "phrase" in anchor or "occurrence" in anchor:
            raise ValueError("episode_end must be true and cannot carry a phrase")
        point, method = episode_end, "episode end including planned tail"
    else:
        if anchor["segment_id"] not in by_id:
            raise ValueError("A cue references a missing segment: " + str(anchor["segment_id"]))
        turn = by_id[anchor["segment_id"]]
        if anchor.get("phrase"):
            point, method = phrase_time(turn, anchor["phrase"], edge, anchor.get("occurrence"))
        else:
            if "occurrence" in anchor:
                raise ValueError("occurrence requires a phrase")
            point, method = turn[edge], "performed segment " + edge
    point += finite(anchor.get("offset_seconds", 0), "anchor offset_seconds")
    if not 0 <= point <= episode_end:
        raise ValueError(f"Cue anchor falls outside the episode: {point:.3f}s")
    return point, method


def gain_plan(cue, length):
    level = finite(cue.get("level_db", -20), "music level_db")
    raw = cue.get("gain_nodes_db", [[0, level], [length, level]])
    if not isinstance(raw, list) or len(raw) < 1:
        raise ValueError("gain_nodes_db must contain [relative_seconds, dB] pairs")
    nodes = []
    for pair in raw:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Each gain node must be [relative_seconds, dB]")
        at, db = finite(pair[0], "gain-node time"), finite(pair[1], "gain-node dB")
        if not 0 <= at <= length + .001:
            raise ValueError("Gain-node time lies outside its music cue")
        if not -120 <= db <= 24:
            raise ValueError("Gain-node dB is outside the numeric safety range (-120 to +24)")
        nodes.append([min(at, length), db])
    if any(a[0] >= b[0] for a, b in zip(nodes, nodes[1:])):
        raise ValueError("Gain nodes must have strictly increasing times")
    fade_in = finite(cue.get("fade_in_seconds", 2), "fade_in_seconds")
    fade_out = finite(cue.get("fade_out_seconds", 3), "fade_out_seconds")
    if fade_in < 0 or fade_out < 0:
        raise ValueError("Music fades cannot have negative durations")
    return nodes, min(length, fade_in), min(length, fade_out)


def plan_cues(script, timeline, episode_end, asset_durations):
    by_id = {turn["id"]: turn for turn in timeline}
    result, seen = [], set()
    for cue in script.get("music_cues", []):
        if not isinstance(cue.get("id"), str) or not cue["id"] or cue["id"] in seen:
            raise ValueError("Every music cue needs a distinct nonempty string id")
        seen.add(cue["id"])
        asset = cue.get("asset")
        if asset not in asset_durations:
            raise ValueError("Missing declared music asset: " + str(asset))
        start, start_method = resolve_anchor(cue["start"], by_id, episode_end)
        end, end_method = resolve_anchor(cue["end"], by_id, episode_end)
        if end <= start:
            raise ValueError("Music cue has no positive duration: " + cue["id"])
        offset = finite(cue.get("source_offset_seconds", 0), "source_offset_seconds")
        available = asset_durations[asset]
        if not 0 <= offset < available:
            raise ValueError("Music source offset falls outside the asset: " + cue["id"])
        allow_loop = cue.get("allow_loop", False)
        if not isinstance(allow_loop, bool):
            raise ValueError("allow_loop must be a Boolean")
        looped = offset + end-start > available + 1/SR
        if looped and not allow_loop:
            raise ValueError(f"Cue {cue['id']} needs {end-start:.3f}s from {offset:.3f}s, but asset is only {available:.3f}s. Choose a fitting excerpt; no loop was added.")
        if looped and available-offset < 2:
            raise ValueError("An explicitly looped excerpt needs at least two seconds of source")
        nodes, fade_in, fade_out = gain_plan(cue, end-start)
        if not isinstance(cue.get("purpose"), str) or not cue["purpose"].strip():
            raise ValueError("Each music cue needs an editorial purpose: " + cue["id"])
        result.append({**cue, "start_anchor": cue["start"], "end_anchor": cue["end"],
                       "start": start, "end": end, "duration": end-start,
                       "source_offset_seconds": offset, "looped": looped, "allow_loop": allow_loop,
                       "gain_nodes_db": nodes, "fade_in_seconds": fade_in, "fade_out_seconds": fade_out,
                       "start_method": start_method, "end_method": end_method})
    result.sort(key=lambda item: item["start"])
    if any(a["end"] > b["start"] + 1e-7 for a, b in zip(result, result[1:])):
        raise ValueError("Music cues overlap. Author explicit non-overlapping handoffs between assets.")
    return result


def archive_turn(turn, script):
    return turn.get("kind") == "archive" or script.get("characters", {}).get(turn["speaker"], {}).get("kind") == "archive"


def validate_inputs(manifest, script):
    expected, received = script["segments"], manifest["segments"]
    if not expected or len({turn["id"] for turn in expected}) != len(expected):
        raise ValueError("Script must contain ordered, uniquely identified segments")
    a = [(s["id"], s["speaker"], s["text"].strip()) for s in expected]
    b = [(s["id"], s["speaker"], s["text"].strip()) for s in received]
    if a != b:
        raise ValueError("Manifest speech text/order/speakers differ from the reviewed script")
    characters = script["characters"]
    for turn, rendered in zip(expected, received):
        if turn["speaker"] not in characters:
            raise ValueError("A speech turn references an unknown character")
        is_archive = archive_turn(turn, script)
        if is_archive:
            if rendered.get("kind") != "archive" or rendered.get("voice_id"):
                raise ValueError("A real archival turn must be marked archive with no TTS voice_id")
        elif rendered.get("kind") == "archive":
            raise ValueError("Manifest relabels scripted speech as archival audio")
        elif rendered.get("voice_id") and rendered["voice_id"] != characters[turn["speaker"]].get("voice_id"):
            raise ValueError("Manifest speech uses a different voice ID from the reviewed cast")
    for role, value in manifest.get("cast", {}).items():
        if role not in characters:
            raise ValueError("Manifest cast has an unknown character: " + role)
        name = value.get("name") if isinstance(value, dict) else value
        if name and name != characters[role].get("name"):
            raise ValueError("Manifest cast differs from reviewed character: " + role)
        if isinstance(value, dict) and value.get("voice_id") and value["voice_id"] != characters[role].get("voice_id"):
            raise ValueError("Manifest cast voice_id differs from reviewed character: " + role)


def timeline_for(manifest, script, durations):
    production = script.get("production", {})
    intro = finite(production.get("intro_clear_seconds", 4), "intro_clear_seconds")
    tail = finite(production.get("tail_seconds", 8), "tail_seconds")
    if intro < 0 or tail < 0:
        raise ValueError("Intro and tail lengths cannot be negative")
    timeline, clock = [], intro
    for i, (written, rendered) in enumerate(zip(script["segments"], manifest["segments"])):
        turn = {**written, **rendered}
        length = finite(durations[turn["id"]], "performed clip duration")
        if length <= 0:
            raise ValueError("Empty performed clip: " + turn["id"])
        # Script editorial decisions take precedence over copied render metadata.
        gap = finite(written.get("gap_after_seconds", rendered.get("gap_after_seconds", HANDOFFS[i % len(HANDOFFS)])), "gap_after_seconds")
        purpose = written.get("gap_purpose", rendered.get("gap_purpose", ""))
        if not 0 <= gap <= 10:
            raise ValueError("Appended gaps must be between 0 and 10 seconds")
        if gap > .4 and (not isinstance(purpose, str) or not purpose.strip()):
            raise ValueError("An intentional gap over 0.4s requires gap_purpose: " + turn["id"])
        if i == len(script["segments"])-1:
            # The tail is explicit production direction, not an additional hidden gap.
            gap, purpose = tail, "planned musical/editorial tail"
        is_archive = archive_turn(written, script)
        turn.update({"start": clock, "end": clock+length, "duration": length,
                     "gap_after_seconds": gap, "gap_purpose": purpose,
                     "kind": "archive" if is_archive else "speech",
                     "voice_id": None if is_archive else script["characters"][turn["speaker"]].get("voice_id")})
        local_words(turn)
        timeline.append(turn)
        clock += length + gap
    return timeline, clock, {"intro_clear_seconds": intro, "tail_seconds": tail}


def audio_from(path):
    try:
        audio, rate = sf.read(path, dtype="float32", always_2d=True)
        audio = np.repeat(audio, 2, axis=1) if audio.shape[1] == 1 else audio[:, :2]
        if rate != SR:
            divisor = math.gcd(rate, SR)
            audio = resample_poly(audio, SR//divisor, rate//divisor).astype(np.float32)
    except (RuntimeError, sf.LibsndfileError):
        result = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                                capture_output=True, check=True)
        audio = np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 2).copy()
    if not len(audio) or not np.isfinite(audio).all():
        raise ValueError("Invalid audio asset: " + str(path))
    return audio


def power_stats(audio):
    magnitude2 = np.mean(audio * audio, axis=1) if audio.ndim == 2 else audio * audio
    active = magnitude2[magnitude2 > .004**2]
    return float(np.sum(active, dtype=np.float64)), len(active)


def active_rms(audio):
    power, count = power_stats(audio)
    return math.sqrt(power/count) if count else 0.0


def music_envelope(length, nodes, fade_in, fade_out, rate=SR):
    count = round(length*rate)
    times = np.arange(count, dtype=np.float64)/rate
    gains = [VOICE_RMS * 10**(db/20) for _, db in nodes]
    envelope = np.interp(times, [at for at, _ in nodes], gains)
    if fade_in:
        envelope *= .5 - .5*np.cos(np.pi*np.minimum(times/fade_in, 1))
    if fade_out:
        remaining = np.maximum(0, (count-1)/rate-times)
        envelope *= .5 - .5*np.cos(np.pi*np.minimum(remaining/fade_out, 1))
    return envelope.astype(np.float32)


def music_excerpt(audio, length, offset, allow_loop):
    count, start = round(length*SR), round(offset*SR)
    source = audio[start:]
    if len(source) >= count:
        return source[:count].copy()
    if not allow_loop:
        raise ValueError("Decoded music is shorter than the planned excerpt; no loop was added")
    crossfade = min(round(1.2*SR), len(source)//5)
    if len(source)-crossfade < SR:
        raise ValueError("Explicit music loop region is too short")
    out = source.copy()
    angle = np.linspace(0, math.pi/2, crossfade, dtype=np.float32)[:, None]
    while len(out) < count:
        joined = out[-crossfade:]*np.cos(angle) + source[:crossfade]*np.sin(angle)
        out = np.concatenate((out[:-crossfade], joined, source[crossfade:]))
    return out[:count]


def descriptive_metrics(script, timeline, cues, duration):
    scored = sum(cue["duration"] for cue in cues)
    metrics = {"music_passages": len(cues), "music_seconds": scored,
               "music_fraction": scored/duration, "dry_fraction": 1-scored/duration,
               "appended_gap_seconds": sum(turn["gap_after_seconds"] for turn in timeline),
               "speech_clip_seconds": sum(turn["duration"] for turn in timeline)}
    # These are observations, never production gates or runtime substitutes.
    if script.get("banter_segment_ids"):
        by_id = {turn["id"]: turn for turn in timeline}
        ids = script["banter_segment_ids"]
        if any(sid not in by_id for sid in ids):
            raise ValueError("banter_segment_ids references a missing turn")
        seconds = max(by_id[sid]["end"] for sid in ids) - min(by_id[sid]["start"] for sid in ids)
        metrics.update({"banter_segment_ids": ids, "banter_seconds": seconds,
                        "banter_in_descriptive_5_to_8_second_range": 5 <= seconds <= 8})
    return metrics


def credit_text(value):
    if isinstance(value, dict):
        return "; ".join(f"{key}: {credit_text(item)}" for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return "; ".join(credit_text(item) for item in value)
    return str(value)


def metadata_escape(value):
    return credit_text(value).replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#").replace("\n", " ")


def chapters_for(script, timeline, duration):
    by_id = {turn["id"]: turn for turn in timeline}
    chapters = []
    for chapter in script.get("chapters", []):
        turn = by_id[chapter["segment_id"]]
        start = 0 if turn is timeline[0] else turn["start"]
        chapters.append({"title": chapter["title"], "segment_id": turn["id"], "start": start})
    chapters.sort(key=lambda item: item["start"])
    if any(a["start"] >= b["start"] for a, b in zip(chapters, chapters[1:])):
        raise ValueError("Chapter starts must be distinct")
    for i, chapter in enumerate(chapters):
        chapter["end"] = chapters[i+1]["start"] if i+1 < len(chapters) else duration
    return chapters


def ffmetadata(script, chapters, credits):
    show = script.get("podcast_title", "Today in Chile")
    voiced_roles = {turn["speaker"] for turn in script["segments"] if not archive_turn(turn, script)}
    names = [item.get("name", role) for role, item in script["characters"].items() if role in voiced_roles]
    voice_note = credits.get("voices", ", ".join(names) + "; synthetic voices.")
    lines = [";FFMETADATA1", "title=" + metadata_escape(show + " — " + script["title"]),
             "artist=" + metadata_escape(" and ".join(names)), "album=" + metadata_escape(show),
             "date=" + metadata_escape(script["date"]),
             "comment=" + metadata_escape("Original scripted conversation. " + credit_text(voice_note) + " " + credit_text(credits))]
    composer = credits.get("music_composer", credits.get("composer"))
    if composer:
        lines.append("composer=" + metadata_escape(composer))
    for chapter in chapters:
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={round(chapter['start']*1000)}",
                  f"END={round(chapter['end']*1000)}", "title=" + metadata_escape(chapter["title"])]
    return "\n".join(lines) + "\n"


def timestamp(seconds):
    rest = round(seconds*1000)
    hours, rest = divmod(rest, 3600000)
    minutes, rest = divmod(rest, 60000)
    seconds, milliseconds = divmod(rest, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{milliseconds:03}"


def vtt_for(script, timeline):
    captions = ["WEBVTT", ""]
    for turn in timeline:
        name = script["characters"][turn["speaker"]].get("name", turn["speaker"])
        spans, aligned = token_spans(turn["text"]), local_words(turn)
        # Keep punctuation from the reviewed script. Long turns get readable
        # word-aligned captions; missing/mismatched alignment stays turn-timed.
        if spans and [item[0] for item in spans] == [item[0] for item in aligned]:
            chunks, i = [], 0
            while i < len(spans):
                j = i+1
                while j < len(spans) and j-i < 12 and aligned[j][2]-aligned[i][1] < 6:
                    j += 1
                a = spans[i][1] if i else 0
                b = spans[j][1] if j < len(spans) else len(turn["text"])
                start = turn["start"] + aligned[i][1]
                end = min(turn["end"], turn["start"]+aligned[j-1][2])
                if end > start:
                    chunks.append((start, end, turn["text"][a:b].strip()))
                i = j
        else:
            chunks = [(turn["start"], turn["end"], turn["text"])]
        for i, (start, end, text) in enumerate(chunks, 1):
            clean = html.escape(" ".join(text.split()), quote=False)
            captions += [f"{turn['id']}-{i}", f"{timestamp(start)} --> {timestamp(end)}",
                         f"<v {html.escape(name, quote=True)}>{clean}", ""]
    return "\n".join(captions)


def loudness_result(stderr):
    match = re.search(r'\{\s*"input_i".*?\}', stderr, re.S)
    if not match:
        raise RuntimeError("FFmpeg did not return loudness measurements")
    measured = json.loads(match.group())
    for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
        finite(measured[key], "loudness " + key)
    return measured


def probe_mp3(path):
    data = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,sample_rate,channels",
         "-of", "json", str(path)], text=True))
    streams = [item for item in data["streams"] if item.get("codec_type") == "audio"]
    if len(streams) != 1 or streams[0].get("codec_name") != "mp3" or streams[0].get("channels") != 2:
        raise ValueError("Final output must contain one stereo MP3 stream")
    return finite(data["format"]["duration"], "encoded duration"), streams[0]


def perform_mix(manifest_path, output, receipt):
    manifest_path, output, receipt = manifest_path.resolve(), output.resolve(), receipt.resolve()
    if output.suffix.lower() != ".mp3" or receipt.suffix.lower() != ".json":
        raise ValueError("Output must end in .mp3 and receipt must end in .json")
    manifest_digest = sha256(manifest_path)
    manifest = read_json(manifest_path)
    script_path = path_from(manifest["script"], manifest_path.parent)
    script_digest = sha256(script_path)
    script = read_json(script_path)
    if receipt in (manifest_path, script_path):
        raise ValueError("The final receipt must not replace an input script or manifest")
    validate_inputs(manifest, script)
    clips, speech_sources = {}, []
    for turn in manifest["segments"]:
        path = path_from(turn["audio_path"], manifest_path.parent)
        clips[turn["id"]] = audio_from(path)
        speech_sources.append({"id": turn["id"], "path": str(path), "sha256": sha256(path)})
    durations = {sid: len(audio)/SR for sid, audio in clips.items()}
    timeline, timeline_duration, production = timeline_for(manifest, script, durations)
    if not MIN_RUNTIME <= timeline_duration <= MAX_RUNTIME:
        raise ValueError(f"Performed runtime is {timeline_duration:.2f}s; revise substantive content/performance to fit 900–1200s. No runtime padding or time stretching was applied.")

    music = manifest.get("music", {})
    asset_paths = {name: path_from(value, manifest_path.parent) for name, value in music.get("assets", {}).items()}
    assets = {path: audio_from(path) for path in set(asset_paths.values())}
    asset_durations = {name: len(assets[path])/SR for name, path in asset_paths.items()}
    asset_hashes = {path: sha256(path) for path in assets}
    cues = plan_cues(script, timeline, timeline_duration, asset_durations)
    metrics = descriptive_metrics(script, timeline, cues, timeline_duration)
    warnings = []
    for cue in cues:
        if "proportional" in cue["start_method"] or "proportional" in cue["end_method"]:
            warnings.append("Approximate word anchor requires listening review: " + cue["id"])
        if cue["looped"]:
            warnings.append("Explicit crossfaded music loop used: " + cue["id"])

    # One static gain per synthetic speaker preserves within-performance dynamics.
    # Archival sound keeps its channels and gets its own static level; never TTS.
    groups, peaks = defaultdict(lambda: [0.0, 0]), defaultdict(float)
    for turn in timeline:
        audio = clips[turn["id"]]
        if turn["kind"] != "archive":
            mono = np.mean(audio, axis=1)
            mono = sosfilt(butter(2, 65, "highpass", fs=SR, output="sos"), mono).astype(np.float32)
            audio = np.repeat(mono[:, None], 2, axis=1)
        clips[turn["id"]] = audio
        group = "archive:"+turn["id"] if turn["kind"] == "archive" else turn["speaker"]
        turn["level_group"] = group
        power, count = power_stats(audio)
        groups[group][0] += power
        groups[group][1] += count
        peaks[group] = max(peaks[group], float(np.max(np.abs(audio))))
    gains = {}
    for group, (power, count) in groups.items():
        rms = math.sqrt(power/count) if count else 0
        if rms <= 0:
            raise ValueError("A voice/archival level group has no measurable speech: " + group)
        gain = min(VOICE_RMS/rms, 10**(6/20), .92/max(peaks[group], .001))
        gains[group] = {"gain": gain, "input_active_rms": rms, "output_active_rms": rms*gain,
                         "target_active_rms": VOICE_RMS}
    mixed = np.zeros((round(timeline_duration*SR), 2), dtype=np.float32)
    for turn in timeline:
        clip = clips.pop(turn["id"]) * gains[turn["level_group"]]["gain"]
        fade = min(round(.004*SR), len(clip)//4)
        if fade:
            clip[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)[:, None]
            clip[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
        start = round(turn["start"]*SR)
        mixed[start:start+len(clip)] += clip
    for cue in cues:
        asset = asset_paths[cue["asset"]]
        excerpt = music_excerpt(assets[asset], cue["duration"], cue["source_offset_seconds"], cue["allow_loop"])
        source_rms = active_rms(excerpt)
        if source_rms <= 1e-7:
            raise ValueError("Music excerpt is silent: " + cue["id"])
        envelope = music_envelope(cue["duration"], cue["gain_nodes_db"], cue["fade_in_seconds"], cue["fade_out_seconds"])
        start = round(cue["start"]*SR)
        count = min(len(excerpt), len(mixed)-start)
        mixed[start:start+count] += excerpt[:count] * (envelope[:count]/source_rms)[:, None]
        cue["source_path"] = str(asset)
        cue["source_active_rms"] = source_rms
        cue["reference_voice_rms"] = VOICE_RMS
    del assets
    peak = float(np.max(np.abs(mixed)))
    safety_gain = min(1.0, .96/max(peak, .001))
    mixed *= safety_gain
    if not np.isfinite(mixed).all():
        raise ValueError("Non-finite samples in mixed episode")

    output.parent.mkdir(parents=True, exist_ok=True)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    # Keep each old deliverable intact until a complete, validated replacement exists.
    with tempfile.TemporaryDirectory(prefix=".mix-", dir=str(output.parent)) as temp:
        temp = Path(temp)
        master, encoded = temp/"master.wav", temp/"episode.mp3"
        sf.write(master, mixed, SR, subtype="PCM_24")
        del mixed
        credits = manifest.get("credits", script.get("credits", {}))
        chapters = chapters_for(script, timeline, timeline_duration)
        metadata = temp/"metadata.txt"
        metadata.write_text(ffmetadata(script, chapters, credits), encoding="utf-8")
        print(f"Prepared {timeline_duration:.2f}s; {len(cues)} editorial music passages. Normalizing.", flush=True)
        analysis = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(master), "-af",
                                   "loudnorm=I=-16:TP=-1.5:LRA=50:print_format=json", "-f", "null", "-"],
                                  capture_output=True, text=True, check=True)
        measured = loudness_result(analysis.stderr)
        normalizer = (f"loudnorm=I=-16:TP=-1.5:LRA=50:measured_I={measured['input_i']}:"
                      f"measured_TP={measured['input_tp']}:measured_LRA={measured['input_lra']}:"
                      f"measured_thresh={measured['input_thresh']}:offset={measured['target_offset']}:"
                      "linear=true:print_format=json")
        encode = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-i", str(master), "-f", "ffmetadata", "-i", str(metadata),
                                 "-map_metadata", "1", "-map_chapters", "1", "-af", normalizer,
                                 "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "160k", str(encoded)],
                                capture_output=True, text=True, check=True)
        normalization = loudness_result(encode.stderr)
        duration, stream = probe_mp3(encoded)
        if not MIN_RUNTIME <= duration <= MAX_RUNTIME:
            raise ValueError(f"Encoded runtime is {duration:.2f}s, outside 900–1200s; no replacement output was installed")
        audio_hash = sha256(encoded)
        asset_receipts = {name: {"path": str(path), "sha256": asset_hashes[path], "duration": asset_durations[name]}
                          for name, path in asset_paths.items()}
        if sha256(script_path) != script_digest or sha256(manifest_path) != manifest_digest:
            raise ValueError("The reviewed script or manifest changed during mixing; no replacement output was installed")
        for source in speech_sources + list(asset_receipts.values()):
            if sha256(source["path"]) != source["sha256"]:
                raise ValueError("A source audio asset changed during mixing; no replacement output was installed")
        final = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                 "title": script["title"], "podcast_title": script.get("podcast_title", "Today in Chile"),
                 "date": script["date"], "language": script["language"],
                 "script": str(script_path), "script_sha256": script_digest,
                 "manifest": str(manifest_path), "manifest_sha256": manifest_digest,
                 "output": str(output), "audio_sha256": audio_hash, "duration": duration,
                 "timeline_duration": timeline_duration, "sample_rate": int(stream["sample_rate"]),
                 "channels": 2, "bitrate": "160k", "master_sample_rate": SR,
                 "cast": script["characters"], "credits": credits, "segments": timeline,
                 "chapters": chapters, "music_cues": cues, "music_assets": asset_receipts,
                 "speech_sources": speech_sources, "production": production,
                 "speaker_levels": gains, "mix_safety_gain": safety_gain,
                 "loudness": {"target_i_lufs": -16, "target_true_peak_dbtp": -1.5,
                              "method": "two-pass FFmpeg loudnorm", "before": measured, "normalization": normalization},
                 "descriptive_metrics": metrics, "warnings": warnings,
                 "review_required": ["performance and pronunciation", "music entries, exits and levels",
                                     "intentional pauses in context", "archive context and rights if used",
                                     "encoded playback and transcript timing"]}
        captions = temp/"episode.vtt"
        captions.write_text(vtt_for(script, timeline), encoding="utf-8")
        final_temp = receipt.with_name(receipt.name+".tmp")
        final_temp.write_text(json.dumps(final, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        encoded.replace(output)
        captions.replace(output.with_suffix(".vtt"))
        final_temp.replace(receipt)
    print(json.dumps({"output": str(output), "receipt": str(receipt), "duration": duration,
                      "descriptive_metrics": metrics, "warnings": warnings}, ensure_ascii=False), flush=True)


def self_test():
    """Pure planning tests: no media decoding, generation, rendering, or file writes."""
    import unittest

    class PlanTests(unittest.TestCase):
        def setUp(self):
            self.turn = {"id": "a", "speaker": "host", "text": "A date is not a paycheck.", "start": 4,
                         "end": 10, "duration": 6, "words": [
                             {"word": word, "start": i*.7, "end": i*.7+.4}
                             for i, word in enumerate(["A", "date", "is", "not", "a", "paycheck"])]}

        def test_word_anchor_and_offset(self):
            at, method = resolve_anchor({"segment_id": "a", "phrase": "not a paycheck", "edge": "end", "offset_seconds": .5}, {"a": self.turn}, 20)
            self.assertAlmostEqual(at, 8.4)
            self.assertEqual(method, "word alignment")

        def test_proportional_fallback_is_marked(self):
            self.turn.pop("words")
            at, method = phrase_time(self.turn, "paycheck", "start")
            self.assertAlmostEqual(at, 9)
            self.assertIn("proportional", method)

        def test_ambiguous_phrase_requires_occurrence(self):
            with self.assertRaisesRegex(ValueError, "repeats"):
                phrase_time(self.turn, "a")
            self.assertAlmostEqual(phrase_time(self.turn, "a", occurrence=2)[0], 6.8)

        def test_absolute_and_episode_end(self):
            self.assertEqual(resolve_anchor({"absolute_seconds": 0}, {}, 20)[0], 0)
            self.assertEqual(resolve_anchor({"episode_end": True, "offset_seconds": -2}, {}, 20)[0], 18)
            with self.assertRaises(ValueError):
                resolve_anchor({"absolute_seconds": 0, "episode_end": True}, {}, 20)

        def test_relative_level_and_smooth_fades(self):
            envelope = music_envelope(4, [[0, -20], [4, -20]], 1, 1, rate=100)
            self.assertAlmostEqual(float(envelope[200]), .01, places=7)
            self.assertEqual(float(envelope[0]), 0)
            self.assertAlmostEqual(float(envelope[-1]), 0, places=7)
            self.assertLess(float(np.max(np.abs(np.diff(envelope)))), .0002)

        def test_any_count_and_source_fit(self):
            cue = {"id": "one", "asset": "theme", "start": {"absolute_seconds": 0},
                   "end": {"absolute_seconds": 12}, "purpose": "A discovery develops."}
            self.assertEqual(plan_cues({"music_cues": []}, [self.turn], 20, {}), [])
            with self.assertRaisesRegex(ValueError, "no loop"):
                plan_cues({"music_cues": [cue]}, [self.turn], 20, {"theme": 10})
            cue["allow_loop"] = True
            self.assertTrue(plan_cues({"music_cues": [cue]}, [self.turn], 20, {"theme": 10})[0]["looped"])

        def test_overlap_and_reversed_nodes(self):
            cue = {"id": "one", "asset": "theme", "start": {"absolute_seconds": 0},
                   "end": {"absolute_seconds": 8}, "purpose": "A discovery develops."}
            other = {**cue, "id": "two", "start": {"absolute_seconds": 7}}
            with self.assertRaisesRegex(ValueError, "overlap"):
                plan_cues({"music_cues": [cue, other]}, [self.turn], 20, {"theme": 30})
            with self.assertRaises(ValueError):
                gain_plan({"gain_nodes_db": [[2, -20], [1, -10]]}, 4)

        def test_explicit_gap_and_archive_voice(self):
            written = {"id": "a", "speaker": "host", "text": "A sentence.", "gap_after_seconds": 2}
            script = {"characters": {"host": {"name": "Chris", "voice_id": "x"}},
                      "segments": [written, {"id": "b", "speaker": "host", "text": "Next."}]}
            manifest = {"segments": [dict(turn) for turn in script["segments"]]}
            with self.assertRaisesRegex(ValueError, "gap_purpose"):
                timeline_for(manifest, script, {"a": 3, "b": 2})
            written["gap_purpose"] = "Let the changed meaning register."
            timeline, end, _ = timeline_for(manifest, script, {"a": 3, "b": 2})
            self.assertEqual(timeline[1]["start"], 9)
            self.assertEqual(end, 19)
            script["segments"][0]["kind"] = "archive"
            with self.assertRaisesRegex(ValueError, "archival"):
                validate_inputs(manifest, script)

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PlanTests))
    return 0 if result.wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Aligned portable-producer manifest")
    parser.add_argument("--output", type=Path, default=Path.cwd()/"outputs/today-in-chile-2026-12-03-v3.mp3")
    parser.add_argument("--receipt", type=Path, help="Final JSON receipt; default: manifest directory/final.json")
    parser.add_argument("--self-test", action="store_true", help="Run pure planning/schema tests without rendering audio")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.manifest is None:
        parser.error("--manifest is required for a mix")
    receipt = args.receipt or args.manifest.resolve().parent/"final.json"
    perform_mix(args.manifest, args.output, receipt)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print("Mix stopped:", error, file=sys.stderr)
        raise SystemExit(1)
