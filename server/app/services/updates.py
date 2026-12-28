"""Keeps the middleware versions in step with a changelog on the web.

The dashboard holds two links: the changelog, and where a setup file is downloaded from ({version} stands
for the version number). They are checked every 24 hours and on request."""
import asyncio, datetime, html.parser, json, re, urllib.error, urllib.request
from urllib.parse import quote, unquote, urlsplit

from .. import config
from ..database import db
from ..models import files

EVERY = datetime.timedelta(hours=24)
MAX_CHANGELOG = 2 * 1024 * 1024
MOST_PER_CHECK = 10
_task = None


class Problem(ValueError):
    """Something wrong with a link or with what it returned, in words for the dashboard."""


# ---- reading a changelog ----
def plain(version):
    """'v2.1.0', 'V 2.1' and '2.1' are the same release."""
    return re.sub(r'(\.0)+$', '', re.sub(r'^[vV]\s*', '', str(version).strip()))


def order(version):
    return [int(n) for n in re.findall(r'\d+', plain(version))]


def _date(text):
    """The first date in the text as yyyy-mm-dd, or ''. 05/06/2026 is read as day/month."""
    for pattern, formats in ((r'\d{4}-\d{2}-\d{2}', ['%Y-%m-%d']), (r'\d{1,2}/\d{1,2}/\d{4}', ['%d/%m/%Y']),
                             (r'\d{1,2}[ -][A-Za-z]{3,9}[ -,]+\d{4}', ['%d %b %Y', '%d %B %Y']),
                             (r'[A-Za-z]{3,9} \d{1,2},? \d{4}', ['%b %d %Y', '%B %d %Y'])):
        if found := re.search(pattern, text):
            value = found.group() if '/' in found.group() or pattern.startswith(r'\d{4}') else re.sub(r'[,\s-]+', ' ', found.group())
            for f in formats:
                try:
                    return datetime.datetime.strptime(value, f).date().isoformat()
                except ValueError:
                    pass
    return ''


# A line that starts a release: "## [2.1] - 2026-12-01", "Version 2.1", "v2.1 (12 Dec 2026)", "2.1.0"
_HEADING = re.compile(r'^\s*(?P<mark>#{1,6}\s*)?(?P<open>\[)?(?P<word>(?:version|release)\s*[:\-]?\s*)?(?P<v>v(?=\d))?(?P<number>\d+(?:\.\d+){1,3})\b(?P<rest>.*)$', re.I)


def _from_text(text):
    releases, current = [], None
    for line in text.splitlines():
        m = _HEADING.match(line)
        rest = m['rest'] if m else ''
        # A bare number only counts when nothing but a date follows, so "2.5 seconds faster" is not a release.
        if m and (m['mark'] or m['open'] or m['word'] or m['v'] or not rest.strip(' -–—:()[]') or _date(rest)):
            current = {'version': m['number'], 'date': _date(rest), 'lines': [], 'url': ''}
            releases.append(current)
        elif re.match(r'^\s*#{1,2}\s', line):
            current = None                  # another heading, such as "Unreleased"
        elif current:
            current['lines'].append(line.rstrip())
    return [{'version': r['version'], 'date': r['date'], 'url': r['url'], 'notes': '\n'.join(r['lines']).strip()} for r in releases]


def _from_json(data):
    if isinstance(data, dict):
        data = next((data[k] for k in ('versions', 'releases', 'changelog') if isinstance(data.get(k), list)), [data])
    releases = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        first = lambda *keys: next((item[k] for k in keys if item.get(k)), '')
        version = re.search(r'\d+(?:\.\d+)*', str(first('version', 'tag_name', 'name')))
        if not version:
            continue
        notes = first('notes', 'changes', 'changelog', 'body', 'description')
        if isinstance(notes, list):
            notes = '\n'.join(f'- {n}' for n in notes)
        url = first('url_download', 'download', 'downloadUrl', 'download_url', 'file')
        if not url and isinstance(item.get('assets'), list):           # GitHub releases
            url = next((a.get('browser_download_url') for a in item['assets'] if str(a.get('name', '')).lower().endswith(('.exe', '.msi', '.zip'))), '')
        releases.append({'version': version.group(), 'date': _date(str(first('date', 'released', 'published_at', 'releaseDate'))),
                         'notes': str(notes).strip(), 'url': str(url)})
    return releases


class _Text(html.parser.HTMLParser):
    """A web page as plain lines, with headings and list items marked."""
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head'):
            self.skip += 1
        elif tag in ('h1', 'h2', 'h3', 'h4'):
            self.out.append('\n## ')
        elif tag == 'li':
            self.out.append('\n- ')
        elif tag in ('p', 'br', 'div', 'tr', 'ul', 'ol'):
            self.out.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'head'):
            self.skip -= 1
        elif tag in ('h1', 'h2', 'h3', 'h4'):
            self.out.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r'\s+', ' ', data))


def parse(text):
    """[{version, date, notes, url}] from JSON, Markdown, plain text or a web page."""
    text = text.lstrip('\ufeff')
    if text.lstrip()[:1] in ('{', '['):
        try:
            found = _from_json(json.loads(text))
        except ValueError:
            found = []
        if found:
            return found
    if re.match(r'\s*<(!doctype|html|head|body|div|h\d)', text, re.I):
        page = _Text()
        page.feed(text)
        text = ''.join(page.out)
    return _from_text(text)


# ---- the web ----
def _open(url):
    if urlsplit(url).scheme not in ('http', 'https'):
        raise Problem('A link must start with http:// or https://')
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'MiddlewareHandler'}), timeout=60)
    except urllib.error.HTTPError as e:
        raise Problem(f'The link answered {e.code}.')
    except (OSError, ValueError) as e:
        raise Problem(f'Cannot open the link: {getattr(e, "reason", e)}')


def _get_text(url):
    with _open(url) as r:
        data = r.read(MAX_CHANGELOG + 1)
    if len(data) > MAX_CHANGELOG:
        raise Problem('The changelog is bigger than 2 MB.')
    return data.decode(r.headers.get_content_charset() or 'utf-8', 'replace')


async def _download(url, version, details):
    """Streams a setup file into storage."""
    r = await asyncio.to_thread(_open, url)
    with r:
        if r.headers.get_content_type() == 'text/html':
            raise Problem('The download link returns a web page, not a file. It must be a direct link.')
        name = r.headers.get_filename() or unquote(urlsplit(r.url).path.rsplit('/', 1)[-1])
        name = re.sub(r'[\x00-\x1f/\\]', '', name)[-150:] or f'setup-{version}'
        stream, size = files.new_upload('', name, details), 0
        try:
            while data := await asyncio.to_thread(r.read, 262144):
                size += len(data)
                if size > config.MAX_UPLOAD:
                    raise Problem(f'The setup file is bigger than {config.MAX_UPLOAD >> 20} MB.')
                await stream.write(data)
            expected = r.headers.get('content-length')
            if not size or (expected and size != int(expected)):
                raise Problem('The download stopped before the file was complete.')
            await stream.close()
        except BaseException:
            await stream.abort()
            raise


# ---- settings and checking ----
async def settings():
    doc = await db.settings.find_one({'_id': 'updates'}) or {}
    checked = doc.get('lastChecked')
    return {'changelogUrl': doc.get('changelogUrl', ''), 'downloadUrl': doc.get('downloadUrl', ''),
            'lastChecked': checked.replace(tzinfo=datetime.timezone.utc).isoformat() if checked else None,
            'message': doc.get('message', ''), 'ok': doc.get('ok', True), 'running': bool(_task and not _task.done())}


async def save(changelog, download):
    links = [str(changelog or '').strip()[:500], str(download or '').strip()[:500]]
    if any(link and urlsplit(link).scheme not in ('http', 'https') for link in links):
        raise ValueError('A link must start with http:// or https://')
    await db.settings.update_one({'_id': 'updates'}, {'$set': {'changelogUrl': links[0], 'downloadUrl': links[1]}}, upsert=True)


async def _bring(release, template, newest):
    """Saves one release with its setup file. Returns a problem with the file, or ''."""
    version = release['version']
    url = release['url']
    if not url and template and ('{version}' in template or newest):
        url = template.replace('{version}', quote(version))
    old = await files.find_version(plain(version))
    if old and not old['missing']:
        await files.describe_version(old['id'], release['notes'], release['date'])
        return ''
    details = {'kind': 'version', 'version': old['version'] if old else version,
               'date': release['date'] or (old['date'] if old else datetime.date.today().isoformat()),
               'notes': release['notes'][:4000]}
    problem = 'No download link for it.'
    if url:
        try:
            await _download(url, version, details)
            problem = ''
        except Problem as e:
            problem = str(e)
    if problem and not old:                 # keep the changelog even without the file
        stream = files.new_upload('', 'No setup file yet', {**details, 'missing': True})
        await stream.close()
    elif not problem and old:
        await files.delete(old['id'])
    return problem


async def _check(wanted):
    s = await settings()
    if not s['changelogUrl']:
        raise Problem('Save the changelog link first.')
    releases = parse(await asyncio.to_thread(_get_text, s['changelogUrl']))
    if not releases:
        raise Problem('No versions were found in the changelog. Each release needs a line with its number, such as "## 2.1".')
    releases.sort(key=lambda r: order(r['version']))
    newest = releases[-1]['version']
    saved = {plain(v['version']): v for v in await files.versions()}
    if wanted:
        chosen = [r for r in releases if plain(r['version']) == plain(wanted)]
        if not chosen:
            raise Problem(f'Version {wanted} is not in the changelog.')
    else:
        # Versions newer than what is saved (only the newest the first time), and saved ones still without a file.
        top = max((order(v) for v in saved), default=None)
        new = [r for r in releases if plain(r['version']) not in saved and (top is None or order(r['version']) > top)]
        new = new[-1:] if top is None else new[-MOST_PER_CHECK:]
        chosen = new + [r for r in releases if saved.get(plain(r['version']), {}).get('missing')]
        for r in releases:                  # notes of saved versions follow the changelog
            have = saved.get(plain(r['version']))
            if have and not have['missing']:
                await files.describe_version(have['id'], r['notes'], r['date'])
    problems, added = [], []
    for r in chosen:
        problem = await _bring(r, s['downloadUrl'], r['version'] == newest)
        if problem:
            problems.append(f'{r["version"]}: {problem}')
        elif plain(r['version']) not in saved or saved[plain(r['version'])]['missing']:
            added.append(r['version'])
    parts = [f'Added {", ".join(added)}.' if added else '']
    if wanted and not added and not problems:
        parts = [f'Version {wanted} is already saved. Its notes were updated.']
    elif not added and not problems:
        parts = [f'No new version. The newest is {newest}.']
    return ' '.join(p for p in parts + problems if p), not problems


async def _run(wanted):
    try:
        message, ok = await _check(wanted)
    except Problem as e:
        message, ok = str(e), False
    except Exception as e:                  # a check must never take the server down
        print(f'update check: {e!r}', flush=True)
        message, ok = 'The check failed. See the server log.', False
    change = {'message': message[:600], 'ok': ok}
    if not wanted:
        change['lastChecked'] = datetime.datetime.now(datetime.timezone.utc)
    await db.settings.update_one({'_id': 'updates'}, {'$set': change}, upsert=True)


def start(wanted=''):
    """Checks in the background, because a setup file can take minutes."""
    global _task
    if _task and not _task.done():
        raise ValueError('A check is already running.')
    _task = asyncio.create_task(_run(str(wanted or '').strip()[:30]))


async def daily():
    s = await settings()
    due = not s['lastChecked'] or datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(s['lastChecked']) >= EVERY
    if s['changelogUrl'] and due and not s['running']:
        start()
