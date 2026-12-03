"""Allow and verify podcast MP3s released by this repository only."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


REPOSITORY = 'neal-jpg/chile-news'
RELEASE_PREFIX = f'https://github.com/{REPOSITORY}/releases/download/'
RELEASE_PATH = re.compile(r'/neal-jpg/chile-news/releases/download/([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9][A-Za-z0-9._-]*\.mp3)')


def release_asset_parts(value):
    address = urlsplit(str(value))
    if address.scheme != 'https' or address.netloc != 'github.com' or address.query or address.fragment:
        return None
    match = RELEASE_PATH.fullmatch(address.path)
    return match.groups() if match else None


def require_release_asset(value):
    parts = release_asset_parts(value)
    if parts is None:
        raise ValueError('External podcast audio must be a query-free HTTPS MP3 asset under ' + RELEASE_PREFIX + '<tag>/<file>.mp3')
    return parts


def verify_release_audio(value, local_audio):
    """Verify GitHub's full-file digest, size, and public ranged playback before publication."""
    tag, filename = require_release_asset(value)
    local_audio = Path(local_audio)
    size = local_audio.stat().st_size
    if not 0 < size < 2 * 1024**3:
        raise ValueError('A GitHub Release asset must be nonempty and under 2 GiB.')
    digest = hashlib.sha256()
    with local_audio.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    expected_digest = 'sha256:' + digest.hexdigest()
    headers = {'User-Agent': 'Today-in-Chile-production', 'Accept': 'application/vnd.github+json'}
    metadata_url = f'https://api.github.com/repos/{REPOSITORY}/releases/tags/{quote(tag, safe="")}'
    with urlopen(Request(metadata_url, headers=headers), timeout=30) as response:
        release = json.load(response)
    if release.get('draft') or not release.get('published_at'):
        raise ValueError('Publish the audio Release before publishing the episode manifest.')
    asset = next((a for a in release.get('assets', [])
                  if a.get('name') == filename and a.get('browser_download_url') == value), None)
    if not asset or asset.get('state') != 'uploaded':
        raise ValueError('The trusted Release does not contain a completed upload at that audio URL.')
    if asset.get('size') != size or asset.get('digest') != expected_digest:
        raise ValueError('The uploaded Release asset does not match the reviewed local MP3 size and SHA256 digest.')
    prefix_size = min(4096, size)
    request = Request(value, headers={'User-Agent': 'Today-in-Chile-production',
                                     'Range': f'bytes=0-{prefix_size-1}'})
    with urlopen(request, timeout=30) as response:
        target = urlsplit(response.geturl())
        if target.scheme != 'https' or not (target.hostname == 'github.com' or (target.hostname or '').endswith('.githubusercontent.com')):
            raise ValueError('The Release download redirected outside GitHub HTTPS asset hosting.')
        content_type = response.headers.get_content_type()
        expected_range = f'bytes 0-{prefix_size-1}/{size}'
        if response.status != 206 or response.headers.get('Content-Range') != expected_range:
            raise ValueError('The uploaded audio did not pass public HTTP Range/seek verification.')
        if content_type not in ('audio/mpeg', 'audio/mp3', 'application/octet-stream'):
            raise ValueError('The uploaded asset is not served as playable audio or a binary download.')
        data = response.read(prefix_size + 1)
    with local_audio.open('rb') as stream:
        if data != stream.read(prefix_size):
            raise ValueError('The public audio bytes differ from the reviewed local MP3.')
    return {'url': value, 'tag': tag, 'asset_id': asset['id'], 'bytes': size,
            'digest': expected_digest, 'range_status': 206, 'content_type': content_type}
