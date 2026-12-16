"""Fuse manual keyword matches with semantic matches, without storing questions."""

from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import sqlite3

import numpy as np

from src.default_settings import AI_HELP_DEFAULTS as CONFIG


_ITEM_BYTES = 7_000
_BATCH_BYTES = 90_000
_BATCH_ITEMS = 96


def _clip(text):
    return text.encode('utf-8')[:_ITEM_BYTES].decode('utf-8', errors='ignore')


def _manual(records, language):
    """Use the best lexical link for shared paragraphs, independent of index order."""
    links = {}
    titles = {}
    for source, paragraph in records:
        links.setdefault(paragraph, source)
        titles.setdefault(paragraph, set()).add(source[2])
    namespace = f"{CONFIG['embedding_model']}\0{CONFIG['embedding_dimensions']}\0{language}\0".encode()
    documents = {}
    rows = []
    for paragraph, source in links.items():
        # Text repeated on several pages should not be biased towards one page.
        prefix = source[2] + '\n' if len(titles[paragraph]) == 1 else ''
        text = _clip(prefix + paragraph)
        digest = sha256(namespace + text.encode()).digest()
        documents[digest] = text
        rows.append(((source, paragraph), digest))
    return rows, documents


def _batches(question, pending):
    # A sentinel keeps the question in memory only. Combine it with the initial
    # document batch, or send the question alone once the index is complete.
    batch = [(None, question)]
    size = len(question.encode())
    for digest, text in pending:
        length = len(text.encode())
        if len(batch) >= _BATCH_ITEMS or size + length > _BATCH_BYTES:
            yield batch
            batch, size = [], 0
        batch.append((digest, text))
        size += length
    yield batch


def _vectors(question, documents, embed):
    """Commit completed batches separately. No database lock spans an API call."""
    base = Path(os.environ.get('LOCALAPPDATA', ''))
    if not base.is_absolute():
        raise OSError('Missing local cache directory')
    directory = base / 'SoLoData' / 'AIHelp'
    directory.mkdir(parents=True, exist_ok=True)
    dimensions = CONFIG['embedding_dimensions']
    vectors = {}
    with closing(sqlite3.connect(directory / 'manual.sqlite3', timeout=2)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS embeddings (digest BLOB PRIMARY KEY, '
                   'vector BLOB NOT NULL, checksum BLOB NOT NULL)')
        for digest in documents:
            row = db.execute('SELECT vector, checksum FROM embeddings WHERE digest=?',
                             (digest,)).fetchone()
            if not row:
                continue
            blob, checksum = row
            if (isinstance(blob, bytes) and len(blob) == dimensions * 4
                    and sha256(digest + blob).digest() == checksum):
                vector = np.frombuffer(blob, dtype='<f4')
                if np.isfinite(vector).all() and abs(np.linalg.norm(vector) - 1) < 1e-5:
                    vectors[digest] = vector
        pending = ((k, documents[k]) for k in sorted(documents.keys() - vectors.keys()))
        for batch in _batches(question, pending):
            values = np.asarray(embed([text for _, text in batch]))
            if (values.shape != (len(batch), dimensions) or values.dtype.kind not in 'fiu'
                    or not np.isfinite(values).all()):
                raise ValueError('Invalid embedding response')
            norms = np.linalg.norm(values, axis=1)
            if not np.isfinite(norms).all() or not np.all(norms > 0):
                raise ValueError('Invalid embedding norm')
            normalized = (values / norms[:, None]).astype('<f4')
            writes = []
            for (digest, _), vector in zip(batch, normalized):
                if digest is None:
                    query = vector
                    continue
                vectors[digest] = vector
                blob = vector.tobytes()
                writes.append((digest, blob, sha256(digest + blob).digest()))
            if writes:
                with db:
                    db.executemany('INSERT OR REPLACE INTO embeddings VALUES (?, ?, ?)', writes)
    return query, vectors


def rerank(question, language, records, embed, lexical_count):
    """Rank public records, with lexical hits first in the input.

    The caller supplies the metered embedding callback and handles failures
    (including unavailable local storage) by retaining its original ranking.
    """
    if not records:
        return []
    rows, documents = _manual(records, language)
    query, vectors = _vectors(_clip(question), documents, embed)
    lexical = {paragraph for _, paragraph in records[:lexical_count]}
    similarities = [float(vectors[digest] @ query) for _, digest in rows]
    semantic = sorted((i for i, cosine in enumerate(similarities) if cosine > 0),
                      key=similarities.__getitem__, reverse=True)

    # Reciprocal rank fusion keeps lexical and cosine scores on equal footing.
    # Use a short rank offset because only eight excerpts can reach the answer.
    scores = [0.0] * len(rows)
    for rank, index in enumerate(semantic, 1):
        scores[index] = 1 / (3 + rank)
    for index, ((_, paragraph), _) in enumerate(rows):
        if paragraph in lexical:
            scores[index] += 1 / (4 + index)
    return [rows[i][0] for i in sorted(range(len(rows)), key=scores.__getitem__, reverse=True)]
