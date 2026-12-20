"""Per-user text chat history, encrypted before any data reaches SQLite."""

from contextlib import closing, contextmanager
import ctypes as ct
from ctypes import wintypes as wt
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from src.default_settings import AI_HELP_DEFAULTS as CONFIG


class StoreError(Exception):
    """Safe failure signal without chat contents or local paths."""


class ChatChanged(StoreError):
    """The selected conversation was removed or updated by another window."""


class _Blob(ct.Structure):
    _fields_ = [('cbData', wt.DWORD), ('pbData', ct.c_void_p)]

    @classmethod
    def of(cls, value):
        return cls(len(value), ct.cast(ct.create_string_buffer(value), ct.c_void_p))


def _crypt(data, scope, *, decrypt=False):
    """DPAPI with user scope and context binding. Never fall back to plaintext."""
    if os.name != 'nt' or type(data) is not bytes or not 0 < len(data) <= 256 * 1024:
        raise StoreError()
    api = ct.WinDLL('crypt32.dll')
    free = ct.WinDLL('kernel32.dll').LocalFree
    free.argtypes = [ct.c_void_p]
    free.restype = ct.c_void_p
    operation = api.CryptUnprotectData if decrypt else api.CryptProtectData
    blob_ptr = ct.POINTER(_Blob)
    operation.argtypes = [blob_ptr, ct.c_void_p, blob_ptr, ct.c_void_p, ct.c_void_p, wt.DWORD, blob_ptr]
    operation.restype = wt.BOOL
    source, extra, output = _Blob.of(data), _Blob.of(scope.encode('ascii')), _Blob()
    # CRYPTPROTECT_UI_FORBIDDEN only. Never set CRYPTPROTECT_LOCAL_MACHINE.
    try:
        if not operation(ct.byref(source), None, ct.byref(extra), None, None, 1, ct.byref(output)):
            raise StoreError()
        return ct.string_at(output.pbData, output.cbData)
    finally:
        ct.memset(source.pbData, 0, source.cbData)
        if output.pbData:
            ct.memset(output.pbData, 0, output.cbData)
            free(output.pbData)


MAX_ANSWER_LENGTH = 24_000
_FIELDS = {'question', 'answer', 'sources', 'steps', 'mode', 'language'}
_UNSAFE = re.compile(r'sk-[a-z0-9_-]{12,}|data\s*:\s*image/|iVBORw0KGgo|/9j/4A|[\x00-\x08\x0b\x0c\x0e-\x1f]', re.I)


def safe_chat_text(value, limit):
    """Apply the same content policy to incoming replies and saved text."""
    return (type(value) is str and len(value) <= limit and bool(value.strip())
            and not _UNSAFE.search(value))


def _text(value, limit):
    if not safe_chat_text(value, limit):
        raise StoreError()


def _token(value):
    _text(value, 96)
    if not re.fullmatch('[A-Za-z0-9_-]+', value):
        raise StoreError()


def _check(turn):
    if type(turn) is not dict or turn.keys() != _FIELDS:
        raise StoreError()
    _text(turn['question'], CONFIG['question_length'])
    _text(turn['answer'], MAX_ANSWER_LENGTH)
    if turn['mode'] not in ('hybrid', 'lexical', 'fallback') or turn['language'] not in ('en', 'ru', 'he'):
        raise StoreError()
    if type(turn['sources']) is not list or len(turn['sources']) > 8:
        raise StoreError()
    for source in turn['sources']:
        if type(source) is not list or len(source) != 3 or source[0] not in ('topic', 'parameter'):
            raise StoreError()
        _token(source[1])
        _text(source[2], 300)
    if type(turn['steps']) is not list or len(turn['steps']) > CONFIG['max_steps']:
        raise StoreError()
    for step in turn['steps']:
        _token(step)


def _check_id(chat_id):
    if type(chat_id) is not str or not re.fullmatch('[0-9a-f]{32}', chat_id):
        raise StoreError()


@contextmanager
def _store():
    try:
        base = Path(os.environ.get('LOCALAPPDATA', ''))
        if not base.is_absolute() or base.drive.startswith('\\\\'):
            raise StoreError()
        folder = base / 'SoLoData' / 'AIHelp'
        folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(folder / 'chats.sqlite3', timeout=1)) as db, db:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA secure_delete=ON')
            db.execute('CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, '
                       'title BLOB NOT NULL, updated TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS turns (seq INTEGER PRIMARY KEY, '
                       'chat TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE, payload BLOB NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS turns_by_chat ON turns(chat)')
            yield db
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RecursionError):
        raise StoreError() from None


def list_chats(*, with_warning=False):
    """Read valid sidebar rows. Leave unreadable rows untouched for recovery."""
    with _store() as db:
        chats = []
        partial = False
        for chat_id, blob, updated in db.execute('SELECT id,title,updated FROM chats ORDER BY updated DESC, rowid DESC'):
            try:
                _check_id(chat_id)
                datetime.fromisoformat(updated)
                title = _crypt(blob, 'title:' + chat_id, decrypt=True).decode('utf-8')
                _text(title, 80)
            except (StoreError, OSError, TypeError, ValueError, OverflowError):
                partial = True
                continue
            chats.append((chat_id, title, updated))
        return (chats, partial) if with_warning else chats


def _revision(db, chat_id, expected):
    row = db.execute('SELECT updated FROM chats WHERE id=?', (chat_id,)).fetchone()
    if not row or (expected is not None and row[0] != expected):
        raise ChatChanged()
    return row[0]


def require_current(chat_id, revision):
    """Check the exact version selected by the user before a network call."""
    _check_id(chat_id)
    if not revision:
        raise ChatChanged()
    with _store() as db:
        _revision(db, chat_id, revision)


def append(chat_id, turn, *, expected=None, return_version=False):
    """Create a conversation with None, or append atomically to an existing chat."""
    _check(turn)
    create = chat_id is None
    if create:
        chat_id = uuid4().hex
    _check_id(chat_id)
    with _store() as db:
        raw = json.dumps(turn, ensure_ascii=False).encode('utf-8')
        blob = _crypt(raw, 'turn:' + chat_id)
        db.execute('BEGIN IMMEDIATE')
        timestamp = datetime.now(timezone.utc)
        if not create:
            previous = datetime.fromisoformat(_revision(db, chat_id, expected))
            # Keep the revision unique even on coarse or adjusted clocks.
            timestamp = max(timestamp, previous + timedelta(microseconds=1))
        now = timestamp.isoformat(timespec='microseconds')
        if create:
            title = ' '.join(turn['question'].split())[:80]
            db.execute('INSERT INTO chats VALUES (?,?,?)',
                       (chat_id, _crypt(title.encode('utf-8'), 'title:' + chat_id), now))
        elif not db.execute('UPDATE chats SET updated=? WHERE id=?', (now, chat_id)).rowcount:
            raise StoreError()
        db.execute('INSERT INTO turns(chat, payload) VALUES (?,?)', (chat_id, blob))
    return (chat_id, now) if return_version else chat_id


def load(chat_id, *, expected=None):
    _check_id(chat_id)
    with _store() as db:
        db.execute('BEGIN')
        _revision(db, chat_id, expected)
        result = []
        for (blob,) in db.execute('SELECT payload FROM turns WHERE chat=? ORDER BY seq', (chat_id,)):
            turn = json.loads(_crypt(blob, 'turn:' + chat_id, decrypt=True))
            _check(turn)
            result.append(turn)
        if not result:
            raise StoreError()
        return result


def delete(chat_id, *, expected=None):
    _check_id(chat_id)
    with _store() as db:
        db.execute('BEGIN IMMEDIATE')
        _revision(db, chat_id, expected)
        if not db.execute('DELETE FROM chats WHERE id=?', (chat_id,)).rowcount:
            raise StoreError()
