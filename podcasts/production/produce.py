#!/usr/bin/env python3
"""Portable production checks, contextual dialogue rendering, and publication prep.

This command never schedules jobs, changes app code, commits, or pushes. It uses
the official ElevenLabs CLI's existing secure sign-in without reading credentials.
Music composition/mixing and editorial review remain explicit production steps.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from podcasts.production.audio_hosting import require_release_asset, verify_release_audio

FIXED_HOST = {'name': 'Chris', 'voice_id': 'iP95p4xoKVk53GoZ742B'}
RETIRED_IDS = {'XrExE9yKIg1WjnnlVkGX'}
RETIRED_NAMES = {'matilda', 'mathilda'}
REVIEW_CHECKS = ('reporting_verified', 'story_edit_verified', 'voices_reviewed',
                 'music_rights_verified', 'music_timing_reviewed', 'speech_verified')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def library(repo):
    path = repo / 'podcasts/episodes.json'
    return read_json(path) if path.exists() else {'show': 'Today in Chile', 'episodes': []}


def forbidden(character, policy):
    name = str(character.get('name', '')).casefold().strip()
    voice = character.get('voice_id', character.get('guest_voice_id'))
    if voice in RETIRED_IDS or name in RETIRED_NAMES:
        return True
    for retired in policy['retired_voices']:
        names = [retired['name']] + retired.get('aliases', [])
        if voice == retired['voice_id'] or name in [n.casefold() for n in names]:
            return True
    return False


def previous_date_episode(episodes, day):
    earlier = [e for e in episodes if date.fromisoformat(e['date']) < day]
    return max(earlier, key=lambda e: e['date']) if earlier else None


def active_guests(policy):
    if any(policy['host'].get(key) != value for key, value in FIXED_HOST.items()):
        raise ValueError('The production policy must retain Chris as the fixed host.')
    return [g for g in policy.get('guest_pool', [])
            if g.get('approved_for_daily') is True and g.get('active', True)
            and not forbidden(g, policy) and g.get('voice_id') != policy['host']['voice_id']]


def select_guest(day, policy, episodes):
    guests = active_guests(policy)
    if not guests:
        raise ValueError('No approved guest voices are configured. Review the guest pool; do not fall back to Matilda or an unreviewed voice.')
    previous = previous_date_episode(episodes, day)
    if previous:
        guests = [g for g in guests if g['voice_id'] != previous.get('guest_voice_id')
                  and g['name'].casefold() != previous.get('guest', '').casefold()]
    if not guests:
        raise ValueError('No approved guest differs from the previous production date. Expand/review the pool before rendering.')
    return guests[day.toordinal() % len(guests)]


def check_date(day, episodes, allow_revision, timezone):
    same = [e for e in episodes if e['date'] == day.isoformat()]
    if same and not allow_revision:
        raise ValueError('An episode already exists for this date. Nothing should be duplicated; use --allow-revision only for an authorized same-day replacement.')
    if same and day != datetime.now(ZoneInfo(timezone)).date():
        raise ValueError('The revision flag only permits replacing the current Santiago production date. Historical episodes remain intact.')
    return same


def is_archive(turn, script):
    return turn.get('kind') == 'archive' or script['characters'][turn['speaker']].get('kind') == 'archive'


def local_path(value, base):
    path = Path(value)
    return path.resolve() if path.is_absolute() else (Path(base) / path).resolve()


def archive_evidence(turn, script, base):
    """Check immutable provenance; this does not replace an editorial rights review."""
    character = script['characters'][turn['speaker']]
    if turn.get('kind') != 'archive' or character.get('kind') != 'archive' or character.get('voice_id') is not None:
        raise ValueError('Archival turns need an archive character, explicit kind, and no synthetic voice ID.')
    if not turn.get('language') or not turn.get('source_ids'):
        raise ValueError('Archival turns need their actual language and reporting source IDs.')
    address = urlsplit(turn.get('source_url', ''))
    if address.scheme not in ('http', 'https') or not address.netloc:
        raise ValueError('Archival evidence needs an actual HTTP/HTTPS source URL.')
    value = turn.get('recorded_audio_path', turn.get('audio_path'))
    proof = turn.get('source_proof') or {}
    if not isinstance(proof, dict):
        raise ValueError('Archival source_proof must be a provenance-file reference with its SHA256 hash.')
    if not value or not turn.get('audio_sha256') or not proof.get('path') or not proof.get('sha256'):
        raise ValueError('Archival evidence needs the recorded file and SHA256 hashes for both audio and provenance JSON.')
    audio = local_path(value, base)
    reference = local_path(proof['path'], base)
    if sha256(audio) != turn['audio_sha256'] or sha256(reference) != proof['sha256']:
        raise ValueError('Archival audio or source proof changed after verification.')
    evidence = read_json(reference)
    documented_urls = [evidence.get(key) for key in ('source_url', 'source_page', 'source_media')]
    documented_hashes = [evidence.get('audio_sha256')] + list(evidence.get('files_sha256', {}).values())
    if turn['source_url'] not in documented_urls or turn['audio_sha256'] not in documented_hashes:
        raise ValueError('The provenance JSON does not document this archival source URL and audio hash.')
    transcript = next((evidence.get(key) for key in ('transcript', 'spanish_quote', 'text') if isinstance(evidence.get(key), str)), None)
    normalize = lambda text: ' '.join(text.split()).casefold().rstrip('.?!')
    if transcript is None or normalize(transcript) != normalize(turn['text']):
        raise ValueError('The archival transcript differs from the verified source quotation.')
    return audio


def validate_script(script, policy, episodes, allow_revision=False, base_dir=None):
    day = date.fromisoformat(script['date'])
    check_date(day, episodes, allow_revision, policy['timezone'])
    if script.get('language') != policy['language']:
        raise ValueError('Production is English only until the user changes that instruction.')
    characters = script['characters']
    if not {'host', 'guest'} <= set(characters):
        raise ValueError('The script needs distinct host and guest characters.')
    for role, character in characters.items():
        if role in ('host', 'guest') and character.get('kind') == 'archive':
            raise ValueError('The regular host and guest must remain separate from archival speakers.')
        if role not in ('host', 'guest') and (character.get('kind') != 'archive' or character.get('voice_id') is not None):
            raise ValueError('Additional characters must identify genuine archival recordings, without synthetic voice IDs.')
    for character in characters.values():
        if forbidden(character, policy):
            raise ValueError('A permanently retired voice/name is present. Matilda must never be rendered again.')
    if characters['host']['name'] != policy['host']['name'] or characters['host']['voice_id'] != policy['host']['voice_id']:
        raise ValueError('Chris is the fixed host; the host name and voice ID must match policy.')
    guest = characters['guest']
    if not any(g['voice_id'] == guest['voice_id'] for g in active_guests(policy)):
        raise ValueError('The selected guest voice ID is not in the approved active pool.')
    previous = previous_date_episode(episodes, day)
    if previous and (guest['voice_id'] == previous.get('guest_voice_id') or guest['name'].casefold() == previous.get('guest', '').casefold()):
        raise ValueError('The guest must differ from the previous production date.')
    source_ids = set()
    for source in script['sources']:
        parsed = urlsplit(source['url'])
        if source['id'] in source_ids or parsed.scheme not in ('https', 'http') or not parsed.netloc:
            raise ValueError('Sources need unique IDs and actual HTTP/HTTPS links.')
        source_ids.add(source['id'])
    if not source_ids:
        raise ValueError('A reported episode needs linked sources.')
    identifiers = []
    for turn in script['segments']:
        if turn['speaker'] not in characters or not turn['text'].strip():
            raise ValueError('Every turn needs an allowed speaker and spoken text.')
        if not re.fullmatch(r'[A-Za-z0-9_-]+', turn['id']):
            raise ValueError('Turn IDs must be safe filename components.')
        if not set(turn.get('source_ids', [])) <= source_ids:
            raise ValueError('A turn cites an unresolved reporting source.')
        if is_archive(turn, script):
            archive_evidence(turn, script, base_dir or Path.cwd())
        identifiers.append(turn['id'])
    if not identifiers or len(set(identifiers)) != len(identifiers):
        raise ValueError('Spoken turns need unique IDs.')
    return day


def build_batches(script, policy, work):
    limit = min(2000, int(policy['dialogue']['request_character_limit']))
    target = min(int(policy['dialogue']['core_character_target']), limit - 300)
    audio_tag = policy['dialogue'].get('audio_tag', 'conversational, unhurried')
    if not isinstance(audio_tag, str) or not audio_tag.strip() or any(c in audio_tag for c in '[]\r\n'):
        raise ValueError('dialogue.audio_tag must be one nonempty direction without brackets or newlines.')
    direction = '[' + audio_tag.strip() + '] '

    def request_characters(turns):
        return sum(len(t['text']) for t in turns) + len(direction) * len({t['speaker'] for t in turns})

    # Real recordings split synthetic dialogue runs and are never sent to the provider,
    # even as neighboring performance context.
    runs, current = [], []
    for turn in script['segments']:
        if is_archive(turn, script):
            if current:
                runs.append(current)
                current = []
        else:
            current.append(turn)
    if current:
        runs.append(current)
    requests = work / 'requests'
    requests.mkdir(parents=True, exist_ok=True)
    batches = []
    for turns in runs:
        pos = 0
        while pos < len(turns):
            end, length = pos, 0
            while end < len(turns) and (length + len(turns[end]['text']) <= target or end == pos):
                length += len(turns[end]['text'])
                end += 1
            core = turns[pos:end]
            if end < len(turns):
                following = {**turns[end], 'context_only': True}
            else:
                speaker = 'guest' if core[-1]['speaker'] == 'host' else 'host'
                following = {'id': 'context-tail', 'speaker': speaker,
                             'text': 'Thank you. Have a good day.', 'context_only': True}
            minimum_following = {**following, 'text': following['text'][:60]}
            if request_characters(core + [minimum_following]) > limit:
                raise ValueError('A single turn is too long for a directed contextual request. Split it at a natural question or thought.')
            context = []
            if (pos and request_characters([turns[pos-1]] + core) < limit - 300
                    and request_characters([turns[pos-1]] + core + [minimum_following]) <= limit):
                context.append({**turns[pos-1], 'context_only': True})
            context.extend(core)
            new_speaker = following['speaker'] not in {t['speaker'] for t in context}
            remaining = limit - request_characters(context) - (len(direction) if new_speaker else 0)
            context.append({**following, 'text': following['text'][:remaining]})
            inputs, seen_speakers = [], set()
            for turn in context:
                tag = direction if turn['speaker'] not in seen_speakers else ''
                seen_speakers.add(turn['speaker'])
                inputs.append({'text': tag + turn['text'],
                               'voice_id': script['characters'][turn['speaker']]['voice_id']})
            if sum(len(t['text']) for t in inputs) > limit:
                raise ValueError('Contextual request exceeds the provider character limit.')
            settings = policy['dialogue']
            payload = {'inputs': inputs, 'model_id': settings['model_id'],
                       'language_code': settings['language_code'], 'settings': {'stability': settings['stability']}}
            digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            name = f'dialogue-{len(batches)+1:02d}-{digest[:12]}'
            request = requests / (name + '.json')
            write_json(request, payload)
            batch = {'name': name, 'payload_sha256': digest, 'request': str(request), 'segments': context}
            write_json(request.with_suffix('.segments.json'), context)
            batches.append(batch)
            pos = end
    write_json(work / 'batches.json', batches)
    return batches


def render_batch(batch, cli, work):
    audio = work / 'audio'
    audio.mkdir(exist_ok=True)
    stem = audio / batch['name']
    complete = stem.with_suffix('.complete.json')
    if complete.exists() and stem.with_suffix('.mp3').exists() and stem.with_suffix('.metadata.json').exists():
        if read_json(complete).get('payload_sha256') == batch['payload_sha256']:
            print('Reusing completed dialogue:', batch['name'], flush=True)
            return
    payload = read_json(batch['request'])
    command = [cli, 'text-to-dialogue', 'convert_with_timestamps', '--json', '-',
               '--output-format', 'mp3_44100_192', '--no-extract', '--format', 'json', '--no-retry']
    result = subprocess.run(command, input=json.dumps(payload), text=True, capture_output=True,
                            env={**os.environ, 'ELEVENLABS_TELEMETRY': 'off'})
    if result.returncode:
        raise RuntimeError(f'ElevenLabs failed for {batch["name"]} (exit {result.returncode}). Check the official client sign-in, quota and provider status; no fallback voice was used.')
    data = json.loads(result.stdout)
    if not data.get('audio_base64') or not data.get('voice_segments') or not data.get('alignment'):
        raise RuntimeError('The provider did not return complete audio and alignment; do not publish this run.')
    stem.with_suffix('.mp3').write_bytes(base64.b64decode(data.pop('audio_base64')))
    write_json(stem.with_suffix('.metadata.json'), data)
    write_json(complete, {'payload_sha256': batch['payload_sha256'], 'bytes': stem.with_suffix('.mp3').stat().st_size})
    print('Rendered dialogue:', batch['name'], flush=True)


def align_turns(script, batches, work, base_dir=None):
    import soundfile as sf
    aligned = {}
    clips = work / 'clips'
    clips.mkdir(exist_ok=True)
    for batch in batches:
        stem = work / 'audio' / batch['name']
        data = read_json(stem.with_suffix('.metadata.json'))
        wave, rate = sf.read(stem.with_suffix('.mp3'), dtype='float32', always_2d=True)
        alignment = data['alignment']
        for i, turn in enumerate(batch['segments']):
            if turn.get('context_only'):
                continue
            spans = [v for v in data['voice_segments'] if v['dialogue_input_index'] == i]
            if not spans:
                raise ValueError('Missing voice alignment for ' + turn['id'])
            start = min(v['start_time_seconds'] for v in spans)
            end = min(max(v['end_time_seconds'] for v in spans), len(wave)/rate)
            a = min(v['character_start_index'] for v in spans)
            b = max(v['character_end_index'] for v in spans)
            raw = ''.join(alignment['characters'][a:b])
            if re.sub(r'\[[^\]]*\]', '', raw).strip() != turn['text']:
                raise ValueError('Provider text does not match the reviewed script: ' + turn['id'])
            clip = wave[round(start*rate):round(end*rate)]
            path = clips / (turn['id'] + '.wav')
            sf.write(path, clip, rate, subtype='PCM_24')
            words = []
            for match in re.finditer(r"\[[^\]]*\]|[A-Za-zÀ-ÿ0-9]+(?:['’][A-Za-z]+)?", raw):
                if match[0].startswith('['):
                    continue
                ia, ib = a + match.start(), a + match.end() - 1
                words.append({'word': match[0],
                              'start': max(0, alignment['character_start_times_seconds'][ia]-start),
                              'end': min(len(clip)/rate, max(0, alignment['character_end_times_seconds'][ib]-start))})
            aligned[turn['id']] = {**turn, 'audio_path': str(path), 'words': words, 'provider_batch': batch['name']}
    for turn in script['segments']:
        if not is_archive(turn, script):
            continue
        path = archive_evidence(turn, script, base_dir or Path.cwd())
        seconds = sf.info(path).duration
        if seconds <= 0:
            raise ValueError('The verified archival file has no audio duration.')
        words = turn.get('word_timestamps', turn.get('words', []))
        if any(not 0 <= float(w['start']) <= float(w['end']) <= seconds + .1 for w in words):
            raise ValueError('Archival word timestamps fall outside the verified recording.')
        aligned[turn['id']] = {**turn, 'kind': 'archive', 'voice_id': None,
                              'audio_path': str(path), 'words': words,
                              'recording_duration': seconds, 'provider': 'verified source recording'}
    if set(aligned) != {t['id'] for t in script['segments']}:
        raise ValueError('The aligned dialogue does not contain every script turn exactly once.')
    return [aligned[t['id']] for t in script['segments']]


def probe(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                             'format=duration:stream=codec_type,codec_name', '-of', 'json', str(path)],
                            text=True, capture_output=True, check=True)
    data = json.loads(result.stdout)
    audio = [s for s in data['streams'] if s.get('codec_type') == 'audio']
    if len(audio) != 1 or audio[0].get('codec_name') != 'mp3' or any(s.get('codec_type') == 'video' for s in data['streams']):
        raise ValueError('Listen publication expects one MP3 audio stream; encode the reviewed mix before preparing the episode.')
    return float(data['format']['duration'])


def validate_final(script, final, audio, policy, script_path=None):
    if final.get('audio_sha256') and final['audio_sha256'] != sha256(audio):
        raise ValueError('The final mix receipt belongs to a different MP3 hash.')
    if script_path and final.get('script_sha256') and final['script_sha256'] != sha256(script_path):
        raise ValueError('The reviewed script changed after the final mix receipt was written.')
    for value in final.get('cast', {}).values():
        character = value if isinstance(value, dict) else {'name': value}
        if forbidden(character, policy):
            raise ValueError('The final receipt still identifies a permanently retired voice.')
    voice_credit = str(final.get('credits', {}).get('voices', '')) if isinstance(final.get('credits'), dict) else ''
    if re.search(r'\b(?:matilda|mathilda)\b', voice_credit, re.I):
        raise ValueError('The final voice credit still names Matilda. Do not relabel an old performance as a new guest.')
    expected = [(s['id'], s['speaker'], s['text'].strip()) for s in script['segments']]
    rendered = [(s['id'], s['speaker'], s['text'].strip()) for s in final['segments']]
    if expected != rendered:
        raise ValueError('Final audio receipt text/order/speakers do not match the script.')
    actual = probe(audio)
    bounds = policy['runtime_seconds']
    if not bounds['minimum'] <= actual <= bounds['maximum']:
        raise ValueError(f'The actual runtime is {actual:.2f}s; revise substantive content/performance to fit 15–20 minutes. Do not pad or time-stretch.')
    if abs(actual-float(final['duration'])) > .15:
        raise ValueError('The actual MP3 duration differs from its final receipt.')
    last_end = 0.0
    source_hashes = {s['id']: s['sha256'] for s in final.get('speech_sources', [])}
    written_turns = {s['id']: s for s in script['segments']}
    for turn in final['segments']:
        written = written_turns[turn['id']]
        if is_archive(written, script):
            if turn.get('kind') != 'archive' or turn.get('voice_id') is not None:
                raise ValueError('The final archival turn must remain genuine source audio with no synthetic voice ID.')
            if source_hashes.get(turn['id']) != written.get('audio_sha256'):
                raise ValueError('The final mix did not use the verified archival source hash.')
        if turn.get('voice_id') and turn['voice_id'] != script['characters'][turn['speaker']]['voice_id']:
            raise ValueError('A final speech turn uses a different voice ID from the reviewed cast.')
        start, end = float(turn['start']), float(turn['end'])
        if not 0 <= start < end <= actual + .1 or start < last_end - .1:
            raise ValueError('The transcript has invalid or overlapping turn times.')
        last_end = end
    return actual


def validate_review(review, script_path, audio_path):
    if review.get('script_sha256') != sha256(script_path) or review.get('audio_sha256') != sha256(audio_path):
        raise ValueError('The review receipt is stale or belongs to different script/audio files.')
    missing = [name for name in REVIEW_CHECKS if review.get(name) is not True]
    script = read_json(script_path)
    if any(is_archive(t, script) for t in script.get('segments', [])) and review.get('archival_verified') is not True:
        missing.append('archival_verified')
    if missing or review.get('approved') is not True:
        raise ValueError('Publication review is incomplete: ' + ', '.join(missing or ['approved']))
    if not review.get('findings') or not review.get('next_episode_actions') or not review.get('reviewed_at'):
        raise ValueError('A review needs substantive findings, next-episode actions and its review time.')


def speaker_label(character):
    name = character['name']
    return name + ' (archival recording)' if character.get('kind') == 'archive' and 'archiv' not in name.casefold() else name


def prepare_publication(args, repo, policy, episodes):
    script_path, audio_path = args.script.resolve(), args.audio.resolve()
    script, final = read_json(script_path), read_json(args.final)
    day = validate_script(script, policy, episodes, args.allow_revision, script_path.parent)
    duration = validate_final(script, final, audio_path, policy, script_path)
    review = read_json(args.review)
    validate_review(review, script_path, audio_path)
    same = check_date(day, episodes, args.allow_revision, policy['timezone'])
    revision = max((int(e.get('revision', 1)) for e in same), default=0)+1
    slug = re.sub(r'[^a-z0-9]+', '-', script['title'].lower()).strip('-')[:72] or 'episode'
    identifier = day.isoformat() + '-' + slug + (f'-r{revision}' if revision > 1 else '')
    audio_relative = 'podcasts/' + identifier + '.mp3'
    release_verification = None
    if args.audio_url:
        require_release_asset(args.audio_url)
        release_verification = verify_release_audio(args.audio_url, audio_path)
        audio_reference = args.audio_url
    elif args.local_audio and same and any(str(e.get('audio', '')).startswith('podcasts/') for e in same):
        audio_reference = audio_relative
    else:
        raise ValueError('New daily episodes require a verified GitHub Release --audio-url. Local audio is only an explicit --local-audio fallback for an existing same-day legacy entry.')
    timings = {s['id']: s for s in final['segments']}
    chapters = final.get('chapters') or [
        {'title': c['title'], 'start': timings[c['segment_id']]['start']} for c in script.get('chapters', [])]
    sources = [{'title': s['title'], 'url': s['url']} for s in script['sources']]
    credits = final.get('credits', {})
    if isinstance(credits, dict):
        text = ' '.join(str(credits.get(k, '')) for k in ('voices', 'format', 'music')).strip()
        terms = credits.get('music_terms', credits.get('music_license'))
        if terms and (urlsplit(terms).scheme not in ('https', 'http') or not urlsplit(terms).netloc):
            raise ValueError('The music license needs an actual HTTP/HTTPS source URL.')
        if terms and not any(s['url'] == terms for s in sources):
            sources.append({'title': 'Music license terms', 'url': terms})
    else:
        text = str(credits)
    if not text:
        raise ValueError('Production and music credits must be recorded before publication.')
    episode = {'id': identifier, 'title': script['title'], 'date': day.isoformat(), 'revision': revision,
               'language': script['language'], 'duration_seconds': duration, 'audio': audio_reference,
               'description': script.get('description', ''), 'host': script['characters']['host']['name'],
               'host_voice_id': script['characters']['host']['voice_id'],
               'guest': script['characters']['guest']['name'], 'guest_voice_id': script['characters']['guest']['voice_id'],
               'chapters': chapters,
               'transcript': [{'speaker': speaker_label(script['characters'][s['speaker']]), 'text': s['text'], 'start': s['start']}
                              for s in final['segments']], 'sources': sources, 'credits': text}
    result = {'show': policy['show'], 'episodes': [e for e in episodes if e['date'] != day.isoformat()] + [episode]}
    result['episodes'].sort(key=lambda e: e['date'], reverse=True)
    print(json.dumps({'episode': identifier, 'duration_seconds': duration, 'guest': episode['guest'],
                      'replaces_same_day': bool(same), 'dry_run': args.dry_run}, indent=2))
    if args.dry_run:
        return
    destination = repo / audio_relative
    if not args.audio_url:
        temporary = destination.with_suffix('.mp3.tmp')
        shutil.copyfile(audio_path, temporary)
        temporary.replace(destination)
    if args.captions:
        shutil.copyfile(args.captions, destination.with_suffix('.vtt'))
    write_json(repo / 'podcasts/episodes.json', result)
    write_json(repo / policy['learning']['directory'] / (day.isoformat() + '.json'),
               {**review, 'date': day.isoformat(), 'episode_id': identifier, 'guest': episode['guest'],
                'guest_voice_id': episode['guest_voice_id'], 'revision': revision, 'publication_stage': 'prepared'})
    review_path = repo / policy['learning']['directory'] / (day.isoformat() + '.json')
    if release_verification:
        saved_review = read_json(review_path)
        saved_review['audio_hosting_verification'] = release_verification
        write_json(review_path, saved_review)
    print('Prepared episode files. Run generate_index.py, verify locally, commit only reviewed production files, publish, and verify the live Listen view and audio.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=REPO)
    parser.add_argument('--policy', type=Path)
    commands = parser.add_subparsers(dest='command', required=True)
    cast = commands.add_parser('select-cast', help='Choose a reviewed guest different from the previous production date.')
    cast.add_argument('--date', required=True)
    remote = commands.add_parser('verify-release-audio', help='Check an already uploaded trusted asset against the reviewed local MP3.')
    remote.add_argument('--audio-url', required=True)
    remote.add_argument('--audio', type=Path, required=True)
    for name in ('validate-script', 'render', 'validate-final', 'prepare-publication'):
        command = commands.add_parser(name)
        command.add_argument('--script', type=Path, required=True)
        command.add_argument('--allow-revision', action='store_true')
        if name == 'render':
            command.add_argument('--work-dir', type=Path, required=True)
            command.add_argument('--cli', help='Official ElevenLabs executable; otherwise ELEVENLABS_CLI or PATH.')
            command.add_argument('--requests-only', action='store_true')
            command.add_argument('--prepare-only', action='store_true')
            command.add_argument('--replace-alignment', action='store_true',
                                 help='Explicitly discard protected, reviewed clip/word-timing corrections when rebuilding alignment; review the result again.')
        if name in ('validate-final', 'prepare-publication'):
            command.add_argument('--final', type=Path, required=True)
            command.add_argument('--audio', type=Path, required=True)
        if name == 'prepare-publication':
            command.add_argument('--review', type=Path, required=True)
            command.add_argument('--captions', type=Path)
            command.add_argument('--dry-run', action='store_true')
            hosting = command.add_mutually_exclusive_group()
            hosting.add_argument('--audio-url', help='Verified MP3 Release URL from neal-jpg/chile-news.')
            hosting.add_argument('--local-audio', action='store_true', help='Explicit fallback for a same-day legacy entry only; not new daily episodes.')
    args = parser.parse_args()
    repo = args.repo.resolve()
    policy = read_json(args.policy or repo / 'podcasts/production-policy.json')
    episodes = library(repo)['episodes']
    if args.command == 'select-cast':
        day = date.fromisoformat(args.date)
        print(json.dumps({'host': policy['host'], 'guest': select_guest(day, policy, episodes)}, indent=2))
        return
    if args.command == 'verify-release-audio':
        print(json.dumps(verify_release_audio(args.audio_url, args.audio), indent=2))
        return
    if args.command == 'prepare-publication':
        prepare_publication(args, repo, policy, episodes)
        return
    script = read_json(args.script)
    validate_script(script, policy, episodes, args.allow_revision, args.script.resolve().parent)
    if args.command == 'validate-script':
        print('Script, source references, fixed host, guest policy and production date are valid.')
    elif args.command == 'validate-final':
        seconds = validate_final(script, read_json(args.final), args.audio, policy, args.script)
        print(f'Final receipt and actual MP3 are consistent: {seconds:.2f}s.')
    elif args.command == 'render':
        if not args.requests_only:
            try:
                import soundfile
            except ImportError:
                raise ValueError('Rendering/alignment requires the Python environment containing SoundFile. No provider request has been made.')
        work = args.work_dir.resolve()
        work.mkdir(parents=True, exist_ok=True)
        import fcntl
        with (work / '.render.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Another render is already using this work directory.')
            manifest_path = work / 'manifest.json'
            if not args.requests_only and manifest_path.exists() and not args.replace_alignment:
                existing = read_json(manifest_path)
                # Marker presence protects corrections even if its value is empty.
                if 'reviewed_alignment' in existing or any('boundary_correction' in turn for turn in existing.get('segments', [])):
                    raise ValueError('Reviewed alignment is protected: rebuilding can discard corrected clip boundaries and word timings. Keep and use the reviewed manifest, or use --replace-alignment only to deliberately discard these corrections and review the result again. No provider request has been made.')
            batches = build_batches(script, policy, work)
            print(f'Prepared {len(batches)} bounded requests.', flush=True)
            if args.requests_only:
                return
            if not args.prepare_only:
                cli = args.cli or os.environ.get('ELEVENLABS_CLI') or shutil.which('elevenlabs')
                if not cli or not Path(cli).is_file():
                    raise ValueError('Official ElevenLabs client not found. Supply --cli or ELEVENLABS_CLI; no alternate account or voice was used.')
                with ThreadPoolExecutor(max_workers=2) as pool:
                    list(pool.map(lambda b: render_batch(b, cli, work), batches))
            segments = align_turns(script, batches, work, args.script.resolve().parent)
            manifest = {'script': str(args.script.resolve()), 'provider': 'ElevenLabs',
                        'model': policy['dialogue']['model_id'],
                        'cast': {k: v['name'] for k, v in script['characters'].items()}, 'segments': segments,
                        'music': script.get('music', {}), 'credits': script.get('credits', {})}
            write_json(work / 'manifest.json', manifest)
            print(f'Prepared {len(segments)} aligned turns. Review performances, supply licensed music, and use the current story-driven mixer; no audio was published.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print('Production stopped:', error, file=sys.stderr)
        raise SystemExit(1)
