"""Trusted release URLs, asset integrity and legacy player compatibility."""
from datetime import datetime
from email.message import Message
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import produce
from podcasts.production import audio_hosting
import podcast_ui


URL = 'https://github.com/neal-jpg/chile-news/releases/download/podcast-2026-12-03/episode.mp3'


class Response(io.BytesIO):
    def __init__(self, content, status=200, headers=None):
        super().__init__(content)
        self.status = status
        self.headers = Message()
        for name, value in (headers or {}).items():
            self.headers[name] = value

    def geturl(self):
        return 'https://release-assets.githubusercontent.com/asset.mp3?temporary-signature=not-stored'


class HostingSafeguards(unittest.TestCase):
    def test_only_exact_repository_release_mp3_urls_are_allowed(self):
        self.assertEqual(audio_hosting.release_asset_parts(URL), ('podcast-2026-12-03', 'episode.mp3'))
        for bad in (URL.replace('https:', 'http:'), URL.replace('github.com/', 'github.com.evil/'),
                    URL.replace('neal-jpg/chile-news', 'other/repository'), URL + '?token=secret',
                    URL + '#fragment', URL.replace('/episode.mp3', '/episode.mp3.exe'),
                    URL.replace('/episode.mp3', '/%2Fepisode.mp3'), URL.replace('github.com/', 'name@github.com/')):
            with self.subTest(url=bad):
                self.assertIsNone(audio_hosting.release_asset_parts(bad))

    def test_matching_asset_digest_size_and_ranged_bytes_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / 'episode.mp3'
            content = b'ID3' + b'x' * 8192
            audio.write_bytes(content)
            digest = 'sha256:' + hashlib.sha256(content).hexdigest()
            metadata = {'draft': False, 'published_at': '2026-12-03T21:10:00Z', 'assets': [
                {'id': 42, 'name': 'episode.mp3', 'browser_download_url': URL,
                 'state': 'uploaded', 'size': len(content), 'digest': digest}]}
            responses = [Response(json.dumps(metadata).encode()), Response(content[:4096], 206,
                         {'Content-Type': 'audio/mpeg', 'Content-Range': f'bytes 0-4095/{len(content)}'})]
            with patch.object(audio_hosting, 'urlopen', side_effect=responses):
                verified = audio_hosting.verify_release_audio(URL, audio)
            self.assertEqual(verified['digest'], digest)
            self.assertEqual(verified['range_status'], 206)
            self.assertNotIn('temporary-signature', json.dumps(verified))
            metadata['assets'][0]['digest'] = 'sha256:' + '0' * 64
            with patch.object(audio_hosting, 'urlopen', return_value=Response(json.dumps(metadata).encode())) as network:
                with self.assertRaisesRegex(ValueError, 'SHA256'):
                    audio_hosting.verify_release_audio(URL, audio)
                self.assertEqual(network.call_count, 1)

    def test_player_accepts_trusted_release_and_preserves_local_legacy(self):
        base = {'id': 'test-episode', 'title': 'An episode', 'date': '2026-12-03', 'duration_seconds': 1000,
                'host': 'Chris', 'guest': 'Roger', 'audio': URL}
        self.assertIn('src="' + URL + '"', podcast_ui._episode(base))
        with self.assertRaisesRegex(ValueError, 'External podcast audio'):
            podcast_ui._episode({**base, 'audio': 'https://other.example/audio.mp3'})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'podcasts').mkdir()
            (root / 'podcasts/legacy.mp3').write_bytes(b'legacy')
            with patch.object(podcast_ui, 'HERE', root):
                self.assertIn('src="podcasts/legacy.mp3"', podcast_ui._episode({**base, 'audio': 'podcasts/legacy.mp3'}))
                with self.assertRaisesRegex(ValueError, 'missing'):
                    podcast_ui._episode({**base, 'audio': 'podcasts/absent.mp3'})

    def test_schedule_notice_changes_generated_footer_only(self):
        obsolete = 'One-off restored edition · Daily automation is not enabled.'
        source = '<main><p>' + obsolete + '</p></main><footer>' + obsolete + '</footer>'
        current = podcast_ui._refresh_schedule_notice(source)
        self.assertIn('<p>' + obsolete + '</p>', current)
        self.assertIn('<footer>Daily podcast production starts at 7:00 AM · Santiago.</footer>', current)
        self.assertEqual(source.count(obsolete), 2)

    def test_publication_uses_verified_url_without_copying_mp3_into_pages(self):
        policy = produce.read_json(Path(__file__).resolve().parent.parent / 'production-policy.json')
        day = datetime.now(ZoneInfo(policy['timezone'])).date().isoformat()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / 'repository'
            (repo / 'podcasts').mkdir(parents=True)
            script_path, final_path, audio, review_path = [root / name for name in ('script.json', 'final.json', 'final.mp3', 'review.json')]
            script = {'title': 'A New Story', 'date': day, 'language': 'en', 'characters': {
                'host': policy['host'], 'guest': {'name': 'Roger', 'voice_id': 'CwhRBWXzGAHq8TQ4Fs17'}},
                'sources': [{'id': 'S1', 'title': 'Reporting', 'url': 'https://example.com/report'}],
                'segments': [{'id': 'turn-001', 'speaker': 'host', 'text': 'A verified opening.', 'source_ids': ['S1']}]}
            final = {'duration': 1000, 'segments': [{**script['segments'][0], 'start': 0, 'end': 10}],
                     'credits': {'voices': 'Chris and Roger', 'music': 'Licensed original music'}}
            produce.write_json(script_path, script); produce.write_json(final_path, final); audio.write_bytes(b'reviewed MP3')
            review = {name: True for name in produce.REVIEW_CHECKS}
            review.update({'approved': True, 'script_sha256': produce.sha256(script_path),
                           'audio_sha256': produce.sha256(audio), 'reviewed_at': day,
                           'findings': {'story': 'Reviewed'}, 'next_episode_actions': ['Carry findings forward']})
            produce.write_json(review_path, review)
            args = SimpleNamespace(script=script_path, final=final_path, audio=audio, review=review_path,
                                   allow_revision=False, audio_url=URL, local_audio=False, dry_run=False, captions=None)
            with patch.object(produce, 'validate_final', return_value=1000), patch.object(produce, 'verify_release_audio', return_value={'url': URL, 'digest': 'verified'}) as verify:
                produce.prepare_publication(args, repo, policy, [])
                verify.assert_called_once_with(URL, audio.resolve())
            self.assertEqual(produce.library(repo)['episodes'][0]['audio'], URL)
            self.assertEqual(list((repo / 'podcasts').glob('*.mp3')), [])
            args.audio_url = None
            args.local_audio = True
            with patch.object(produce, 'validate_final', return_value=1000):
                with self.assertRaisesRegex(ValueError, 'New daily episodes require'):
                    produce.prepare_publication(args, repo, policy, [])


if __name__ == '__main__':
    unittest.main()
