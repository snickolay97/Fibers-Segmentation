"""Bounded Responses and Embeddings requests sharing a monthly spending ledger."""

import base64
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import sqlite3
import ssl
import struct

from src.default_settings import AI_HELP_DEFAULTS as CONFIG
from . import help_credentials

USD = 1_000_000_000
STOP = (CONFIG['budget_usd'] - CONFIG['reserve_usd']) * USD
# One token per UTF-8 byte plus framing overhead, full uncached standard price.
HOLD = ((CONFIG['input_bytes'] + 1024) * CONFIG['input_rate']
        + CONFIG['max_output_tokens'] * CONFIG['output_rate'])
IMAGE_HOLD = CONFIG['image_token_reserve'] * CONFIG['input_rate']


class HelpError(Exception):
    """Only a fixed UI message ID may cross the worker boundary."""


def month():
    return datetime.now(timezone.utc).strftime('%Y-%m')


@contextmanager
def ledger():
    base = Path(os.environ['LOCALAPPDATA'])
    if not base.is_absolute():
        raise HelpError('ledger')
    directory = base / 'SoLoData' / 'AIHelp'
    directory.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / 'usage.sqlite3', timeout=0.5)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS usage (month TEXT PRIMARY KEY, '
                   "amount INTEGER NOT NULL CHECK(typeof(amount)='integer' AND amount>=0))")
        yield db


def spent():
    with ledger() as db:
        row = db.execute('SELECT amount FROM usage WHERE month=?', (month(),)).fetchone()
        return row[0] if row else 0


def reserve(hold=HOLD, *, leave=0):
    period = month()
    with ledger() as db:
        db.execute('INSERT OR IGNORE INTO usage VALUES (?, 0)', (period,))
        changed = db.execute('UPDATE usage SET amount=amount+? WHERE month=? AND amount<=?',
                             (hold, period, STOP - hold - leave))
        if not changed.rowcount:
            raise HelpError('limit')
    return period


def settle(period, cost, hold=HOLD):
    with ledger() as db:
        if not db.execute('UPDATE usage SET amount=amount-?+? WHERE month=? AND amount>=?',
                          (hold, cost, period, hold)).rowcount:
            raise HelpError('ledger')


def _send(key, body, *, embeddings=False):
    # Fixed HTTPS host. http.client never follows redirects or retries. Avoid
    # environment-driven TLS key logging, proxies and custom API base URLs.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    connection = http.client.HTTPSConnection('api.openai.com', timeout=60, context=context)
    try:
        method, path = ('GET', '/v1/models/' + CONFIG['model']) if body is None else ('POST', '/v1/responses')
        if embeddings:
            path = '/v1/embeddings'
        connection.request(method, path, body,
                           {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, response.read(4 * 1024 * 1024 if embeddings else 512 * 1024)
    finally:
        connection.close()


def fingerprint(key):
    """Ephemeral account binding for the lifetime of an open chat."""
    return sha256(key.encode('ascii')).digest() if key else None


def _request(body, hold, *, embeddings=False, leave=0, account=None):
    """Ambiguous failures keep the full reservation, even if the process exits."""
    try:
        key = help_credentials.read_key()
    except (OSError, ValueError):
        raise HelpError('vault') from None
    if not key:
        raise HelpError('missing')
    if account is not None and fingerprint(key) != account:
        raise HelpError('changed')
    period = reserve(hold, leave=leave) if body is not None else None
    try:
        status, raw = _send(key, body, embeddings=True) if embeddings else _send(key, body)
    except Exception:
        raise HelpError('network') from None
    if 400 <= status < 500 and status != 408:
        if period:
            settle(period, 0, hold)
        if embeddings and status in (403, 404):
            raise HelpError('embedding_denied')
        if status in (401, 403, 404):
            raise HelpError('denied')
        raise HelpError('quota' if status == 429 else 'rejected')
    if status != 200:
        raise HelpError('network')
    if period is None:
        return None
    if key.encode('ascii') in raw:
        raise HelpError('invalid')
    try:
        result = json.loads(raw)
        usage = result['usage']
        incoming, outgoing = ((usage['total_tokens'], 0) if embeddings
                              else (usage['input_tokens'], usage['output_tokens']))
        if not all(type(n) is int and 0 <= n <= 1_000_000 for n in (incoming, outgoing)):
            raise ValueError
        cost = incoming * CONFIG['embedding_rate' if embeddings else 'input_rate'] + outgoing * CONFIG['output_rate']
        settle(period, cost, hold)
        if embeddings:
            return result['data']
        if result['status'] != 'completed':
            raise HelpError('incomplete')
        answer = '\n'.join(part['text'] for item in result['output']
                           if item['type'] == 'message' for part in item['content']
                           if part['type'] == 'output_text').strip()
        if not answer or key in answer:
            raise ValueError
        return answer
    except (KeyError, TypeError, ValueError, RecursionError):
        raise HelpError('invalid') from None


def ask(body, image=None, *, account=None):
    """Images enter only the current request, outside text retrieval and chat history."""
    if body is not None and len(body) > CONFIG['input_bytes']:
        raise HelpError('large')
    hold = HOLD
    if image is not None:
        if (body is None or not 24 <= len(image) <= 7_000_000
                or not image.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR')):
            raise HelpError('capture_error')
        width, height = struct.unpack('>II', image[16:24])
        if not 0 < width <= 1440 or not 0 < height <= 1000:
            raise HelpError('capture_error')
        request = json.loads(body)
        request['input'] = [dict(role='user', content=[
            dict(type='input_text', text=request['input']),
            dict(type='input_image', detail='high',
                 image_url='data:image/png;base64,' + base64.b64encode(image).decode('ascii')),
        ])]
        body = json.dumps(request, ensure_ascii=False).encode('utf-8')
        hold += IMAGE_HOLD
    return _request(body, hold, account=account)


def embed(texts, *, leave=HOLD, account=None):
    """Bound each batch by UTF-8 size and keep capacity for the actual answer."""
    lengths = [len(t.encode('utf-8')) for t in texts]
    if (not 1 <= len(texts) <= 96 or sum(lengths) > 90_000
            or any(not 0 < size <= 7000 for size in lengths)):
        raise HelpError('large')
    payload = dict(model=CONFIG['embedding_model'], dimensions=CONFIG['embedding_dimensions'],
                   encoding_format='float', input=texts)
    hold = (sum(lengths) + 16 * len(texts)) * CONFIG['embedding_rate']
    data = _request(json.dumps(payload, ensure_ascii=False).encode('utf-8'), hold,
                    embeddings=True, leave=leave, account=account)
    try:
        ordered = sorted(data, key=lambda row: row['index'])
        if [row['index'] for row in ordered] != list(range(len(texts))):
            raise ValueError
        return [row['embedding'] for row in ordered]
    except (KeyError, TypeError, ValueError):
        raise HelpError('invalid') from None
