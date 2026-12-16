"""Bounded, stateless text requests and a shared local estimate of monthly spend."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import sqlite3
import ssl

from src.default_settings import AI_HELP_DEFAULTS as CONFIG
from . import help_credentials

USD = 1_000_000_000
STOP = (CONFIG['budget_usd'] - CONFIG['reserve_usd']) * USD
# One token per UTF-8 byte plus framing overhead, full uncached standard price.
HOLD = ((CONFIG['input_bytes'] + 1024) * CONFIG['input_rate']
        + CONFIG['max_output_tokens'] * CONFIG['output_rate'])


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


def reserve():
    period = month()
    with ledger() as db:
        db.execute('INSERT OR IGNORE INTO usage VALUES (?, 0)', (period,))
        changed = db.execute('UPDATE usage SET amount=amount+? WHERE month=? AND amount<=?',
                             (HOLD, period, STOP - HOLD))
        if not changed.rowcount:
            raise HelpError('limit')
    return period


def settle(period, cost):
    with ledger() as db:
        if not db.execute('UPDATE usage SET amount=amount-?+? WHERE month=? AND amount>=?',
                          (HOLD, cost, period, HOLD)).rowcount:
            raise HelpError('ledger')


def _send(key, body):
    # Fixed HTTPS host. http.client never follows redirects or retries. Avoid
    # environment-driven TLS key logging, proxies and custom API base URLs.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    connection = http.client.HTTPSConnection('api.openai.com', timeout=60, context=context)
    try:
        method, path = ('GET', '/v1/models/' + CONFIG['model']) if body is None else ('POST', '/v1/responses')
        connection.request(method, path, body,
                           {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, response.read(512 * 1024)
    finally:
        connection.close()


def ask(body):
    """Return plain text. Keep the full hold on ambiguous network/billing failures."""
    if body is not None and len(body) > CONFIG['input_bytes']:
        raise HelpError('large')
    try:
        key = help_credentials.read_key()
    except (OSError, ValueError):
        raise HelpError('vault') from None
    if not key:
        raise HelpError('missing')
    period = reserve() if body is not None else None
    try:
        status, raw = _send(key, body)
    except Exception:
        raise HelpError('network') from None
    if 400 <= status < 500 and status != 408:
        if period:
            settle(period, 0)
        if status in (401, 403, 404):
            raise HelpError('denied')
        raise HelpError('quota' if status == 429 else 'rejected')
    if status != 200:
        raise HelpError('network')
    if period is None:
        return None
    try:
        result = json.loads(raw)
        usage = result['usage']
        incoming, outgoing = usage['input_tokens'], usage['output_tokens']
        if not all(type(n) is int and 0 <= n <= 1_000_000 for n in (incoming, outgoing)):
            raise ValueError
        cost = incoming * CONFIG['input_rate'] + outgoing * CONFIG['output_rate']
        settle(period, cost)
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
