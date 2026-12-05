"""Focused safeguards for recurring publication; no network or audio generation."""
import copy
from datetime import datetime, timedelta
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zoneinfo import ZoneInfo


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('produce', HERE / 'produce.py')
produce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(produce)


class ProductionSafeguards(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((HERE.parent / 'production-policy.json').read_text())
        self.day = datetime.now(ZoneInfo(self.policy['timezone'])).date()
        self.previous = [{'date': (self.day-timedelta(days=1)).isoformat(),
                          'guest': 'Roger', 'guest_voice_id': 'CwhRBWXzGAHq8TQ4Fs17'}]
        self.script = {'date': self.day.isoformat(), 'language': 'en',
                       'characters': {'host': copy.deepcopy(self.policy['host']),
                                      'guest': {'name': 'River', 'voice_id': 'SAz9YHcvj6GT2YYXdXww'}},
                       'sources': [{'id': 'S1', 'url': 'https://example.com/report'}],
                       'segments': [{'id': 'test-001', 'speaker': 'host', 'text': 'What changed?', 'source_ids': ['S1']},
                                    {'id': 'test-002', 'speaker': 'guest', 'text': 'The question has a documented answer.'}]}

    def validate(self, **options):
        return produce.validate_script(self.script, self.policy, options.pop('episodes', self.previous), **options)

    def test_current_approved_cast_passes(self):
        self.assertEqual(self.validate(), self.day)

    def test_matilda_cannot_be_reintroduced_with_a_new_name(self):
        self.script['characters']['guest'] = {'name': 'New Guest', 'voice_id': 'XrExE9yKIg1WjnnlVkGX'}
        self.policy['retired_voices'] = []
        with self.assertRaisesRegex(ValueError, 'retired'):
            self.validate()

    def test_renaming_previous_voice_does_not_satisfy_rotation(self):
        alias = {'name': 'New Roger', 'voice_id': 'CwhRBWXzGAHq8TQ4Fs17', 'approved_for_daily': True}
        self.policy['guest_pool'].append(alias)
        self.script['characters']['guest'] = alias
        with self.assertRaisesRegex(ValueError, 'previous production date'):
            self.validate()

    def test_host_voice_cannot_be_replaced(self):
        self.script['characters']['host']['voice_id'] = self.script['characters']['guest']['voice_id']
        with self.assertRaisesRegex(ValueError, 'fixed host'):
            self.validate()

    def test_duplicate_date_requires_explicit_same_day_revision(self):
        episodes = self.previous + [{'date': self.day.isoformat(), 'guest': 'Old Guest'}]
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.validate(episodes=episodes)
        self.assertEqual(self.validate(episodes=episodes, allow_revision=True), self.day)
        yesterday = self.day-timedelta(days=1)
        with self.assertRaisesRegex(ValueError, 'Historical'):
            produce.check_date(yesterday, self.previous, True, self.policy['timezone'])

    def test_pool_failure_does_not_fall_back_to_retired_voice(self):
        self.policy['guest_pool'] = []
        with self.assertRaisesRegex(ValueError, 'No approved guest'):
            produce.select_guest(self.day, self.policy, self.previous)

    def test_bounded_requests_preserve_every_core_turn_and_change_cache_for_voice(self):
        self.script['segments'] *= 1
        self.script['segments'] = [{'id': f'test-{i:03}', 'speaker': 'host' if i % 2 else 'guest',
                                    'text': ('This is a complete contextual performance sentence. ' * 7).strip()}
                                   for i in range(1, 12)]
        with tempfile.TemporaryDirectory() as directory:
            batches = produce.build_batches(self.script, self.policy, Path(directory))
            ids = [s['id'] for batch in batches for s in batch['segments'] if not s.get('context_only')]
            self.assertEqual(ids, [s['id'] for s in self.script['segments']])
            for batch in batches:
                payload = produce.read_json(batch['request'])
                self.assertLessEqual(sum(len(t['text']) for t in payload['inputs']), 2000)
                seen = set()
                for turn, rendered in zip(batch['segments'], payload['inputs']):
                    first = turn['speaker'] not in seen
                    self.assertEqual(rendered['text'].startswith('[conversational, unhurried] '), first)
                    seen.add(turn['speaker'])
                self.assertEqual(seen, {'host', 'guest'})
            self.script['characters']['guest'] = self.policy['guest_pool'][0]
            changed = produce.build_batches(self.script, self.policy, Path(directory))
            self.assertNotEqual(batches[0]['payload_sha256'], changed[0]['payload_sha256'])

    def test_two_speaker_directions_reserve_context_characters_at_limit(self):
        self.script['segments'] = [
            {'id': 'near-limit-001', 'speaker': 'host', 'text': 'a' * 1400},
            {'id': 'near-limit-002', 'speaker': 'guest', 'text': 'b' * 600}]
        self.policy['dialogue']['audio_tag'] = 'conversational, unhurried, attentive'
        direction = '[conversational, unhurried, attentive] '
        with tempfile.TemporaryDirectory() as directory:
            batches = produce.build_batches(self.script, self.policy, Path(directory))
            first = produce.read_json(batches[0]['request'])['inputs']
            self.assertEqual(sum(len(t['text']) for t in first), 2000)
            self.assertTrue(all(t['text'].startswith(direction) for t in first))
            for batch in batches:
                payload = produce.read_json(batch['request'])
                self.assertLessEqual(sum(len(t['text']) for t in payload['inputs']), 2000)

    def test_review_receipt_cannot_be_reused_after_audio_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            script, audio = Path(directory) / 'script.json', Path(directory) / 'audio.mp3'
            script.write_text('{}'); audio.write_bytes(b'reviewed audio')
            review = {key: True for key in produce.REVIEW_CHECKS}
            review.update({'approved': True, 'script_sha256': produce.sha256(script),
                           'audio_sha256': produce.sha256(audio), 'reviewed_at': self.day.isoformat(),
                           'findings': {'voice': 'Checked'}, 'next_episode_actions': ['Use this finding']})
            produce.validate_review(review, script, audio)
            audio.write_bytes(b'new unreviewed audio')
            with self.assertRaisesRegex(ValueError, 'stale'):
                produce.validate_review(review, script, audio)

    def test_verified_archive_is_never_sent_to_synthesis_even_as_context(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio, evidence = root / 'source.wav', root / 'evidence.json'
            audio.write_bytes(b'an independently verified archival excerpt')
            quote = 'unas palabras originales del archivo'
            url = 'https://example.com/original-report'
            produce.write_json(evidence, {'source_url': url, 'audio_sha256': produce.sha256(audio), 'transcript': quote})
            self.script['characters']['archive_rau'] = {'name': 'Tomás Rau', 'kind': 'archive', 'voice_id': None}
            archived = {'id': 'test-archive', 'speaker': 'archive_rau', 'kind': 'archive',
                        'text': quote, 'language': 'es', 'source_ids': ['S1'],
                        'recorded_audio_path': str(audio), 'audio_sha256': produce.sha256(audio),
                        'source_url': url, 'source_proof': {'path': str(evidence), 'sha256': produce.sha256(evidence)}}
            self.script['segments'].insert(1, archived)
            self.validate()
            batches = produce.build_batches(self.script, self.policy, root)
            self.assertEqual(len(batches), 2)
            for batch in batches:
                payload = produce.read_json(batch['request'])
                self.assertNotIn(quote, json.dumps(payload))
                self.assertTrue(all(t['voice_id'] is not None for t in payload['inputs']))
            self.assertEqual(produce.speaker_label(self.script['characters']['archive_rau']), 'Tomás Rau (archival recording)')
            audio.write_bytes(b'an altered source file')
            with self.assertRaisesRegex(ValueError, 'changed after verification'):
                self.validate()

    def test_archive_without_provenance_is_rejected(self):
        self.script['characters']['archive_rau'] = {'name': 'Tomás Rau', 'kind': 'archive', 'voice_id': None}
        self.script['segments'].insert(1, {'id': 'test-archive', 'speaker': 'archive_rau',
                                         'kind': 'archive', 'text': 'unas palabras originales', 'language': 'es',
                                         'source_ids': ['S1'], 'source_url': 'https://example.com/report',
                                         'recorded_audio_path': '/unverified/source.wav'})
        with self.assertRaisesRegex(ValueError, 'SHA256'):
            self.validate()

    def test_render_protects_existing_alignment_before_requests_or_clip_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            produce.write_json(root / 'podcasts/production-policy.json', self.policy)
            script_path = root / 'script.json'
            produce.write_json(script_path, self.script)
            work = root / 'run'
            manifest, clip = work / 'manifest.json', work / 'clips/test-001.wav'
            clip.parent.mkdir(parents=True)
            clip.write_bytes(b'reviewed crop with complete final word')
            for marker in ({'boundary_correction': {'source_start': .1, 'source_end': .9}},
                           {'boundary_correction': None}, {'reviewed_alignment': False}):
                reviewed = {'segments': [{'id': 'test-001', 'words': [
                    {'word': 'changed', 'start': .2, 'end': .8}]}]}
                if 'boundary_correction' in marker:
                    reviewed['segments'][0].update(marker)
                else:
                    reviewed.update(marker)
                produce.write_json(manifest, reviewed)
                before = (manifest.read_bytes(), clip.read_bytes())
                for flags in ([], ['--prepare-only']):
                    with self.subTest(marker=marker, flags=flags), mock.patch.object(sys, 'argv', [
                            'produce.py', '--repo', str(root), 'render', '--script', str(script_path),
                            '--work-dir', str(work), *flags]), \
                            mock.patch.dict(sys.modules, {'soundfile': mock.Mock()}), \
                            mock.patch.object(produce, 'build_batches') as batches, \
                            mock.patch.object(produce, 'align_turns') as align:
                        with self.assertRaisesRegex(ValueError, '--replace-alignment'):
                            produce.main()
                        batches.assert_not_called()
                        align.assert_not_called()
                        self.assertEqual((manifest.read_bytes(), clip.read_bytes()), before)

    def test_explicit_alignment_replacement_and_requests_only_remain_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            produce.write_json(root / 'podcasts/production-policy.json', self.policy)
            script_path = root / 'script.json'
            produce.write_json(script_path, self.script)
            work = root / 'run'
            manifest = work / 'manifest.json'
            produce.write_json(manifest, {'reviewed_alignment': 'existing corrected alignment'})
            before = manifest.read_bytes()
            arguments = ['produce.py', '--repo', str(root), 'render', '--script', str(script_path),
                         '--work-dir', str(work)]
            with mock.patch.object(sys, 'argv', arguments + ['--requests-only']), \
                    mock.patch.object(produce, 'build_batches', return_value=[]) as batches, \
                    mock.patch.object(produce, 'align_turns') as align:
                produce.main()
                batches.assert_called_once()
                align.assert_not_called()
                self.assertEqual(manifest.read_bytes(), before)
            segments = [{'id': 'test-001', 'words': []}]
            with mock.patch.object(sys, 'argv', arguments + ['--prepare-only', '--replace-alignment']), \
                    mock.patch.dict(sys.modules, {'soundfile': mock.Mock()}), \
                    mock.patch.object(produce, 'build_batches', return_value=[]), \
                    mock.patch.object(produce, 'align_turns', return_value=segments) as align:
                produce.main()
                align.assert_called_once_with(self.script, [], work.resolve(), root.resolve())
                self.assertEqual(produce.read_json(manifest)['segments'], segments)

    def test_unmarked_alignment_still_rebuilds_without_replacement_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            produce.write_json(root / 'podcasts/production-policy.json', self.policy)
            script_path = root / 'script.json'
            produce.write_json(script_path, self.script)
            work = root / 'run'
            manifest = work / 'manifest.json'
            produce.write_json(manifest, {'segments': self.script['segments']})
            with mock.patch.object(sys, 'argv', [
                    'produce.py', '--repo', str(root), 'render', '--script', str(script_path),
                    '--work-dir', str(work), '--prepare-only']), \
                    mock.patch.dict(sys.modules, {'soundfile': mock.Mock()}), \
                    mock.patch.object(produce, 'build_batches', return_value=[]), \
                    mock.patch.object(produce, 'align_turns', return_value=[]) as align:
                produce.main()
                align.assert_called_once()
                self.assertEqual(produce.read_json(manifest)['segments'], [])


if __name__ == '__main__':
    unittest.main()
