"""Append-only annotation feedback and immutable, native-grid binary evidence."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import uuid

import numpy as np
import tifffile

from .i18n import tr
from .project import timestamp
from .storage_names import filesystem_path


def _invalid():
    return ValueError(tr('Invalid training annotation format.'))


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _key(key):
    if not isinstance(key, str) or not re.fullmatch('[0-9a-f]{64}', key):
        raise _invalid()
    return key


def packed_mask(mask):
    if not isinstance(mask, np.ndarray) or mask.ndim != 2 or mask.dtype != bool or mask.size > 32_000_000:
        raise _invalid()
    return b'SDM1' + struct.pack('>II', *mask.shape) + np.packbits(mask).tobytes()


def mask_key(mask):
    return _digest(packed_mask(mask))


def image_key(pixels):
    digest = hashlib.sha256((pixels.dtype.str+'|').encode('ascii'))
    digest.update(struct.pack('>II', *pixels.shape))
    digest.update(memoryview(np.ascontiguousarray(pixels)).cast('B'))
    return digest.hexdigest()


def unpack_mask(data, key, shape=None):
    if len(data) < 12 or data[:4] != b'SDM1' or _digest(data) != key:
        raise _invalid()
    h, w = struct.unpack('>II', data[4:12])
    if (h*w > 32_000_000 or len(data) != 12+(h*w+7)//8
            or shape is not None and (h,w) != tuple(shape)):
        raise _invalid()
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8, offset=12), count=h*w).reshape(h, w).view(bool)


class ContentStore:
    def __init__(self, root):
        self.root = filesystem_path(root)

    def _publish(self, target, write):
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file():
            return
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            staged = Path(temp.name)
        try:
            write(staged)
            try:
                os.link(staged, target)
            except FileExistsError:
                pass
            except OSError:
                # Filesystems without hard links can still atomically publish identical content.
                if not target.exists():
                    os.replace(staged, target)
        finally:
            staged.unlink(missing_ok=True)

    def put_mask(self, mask):
        data = packed_mask(mask)
        key = _digest(data)
        self.put_packed(key, data)
        return key

    def put_packed(self, key, data):
        if _digest(data) != _key(key):
            raise _invalid()
        target = self.root/(key+'.mask')
        self._publish(target, lambda p: p.write_bytes(data))
        if _digest(target.read_bytes()) != key:
            raise _invalid()

    def read_mask(self, key, shape=None):
        data = (self.root/(_key(key)+'.mask')).read_bytes()
        return unpack_mask(data, key, shape)

    def link_mask(self, key, target):
        source = self.root/(_key(key)+'.mask')
        if _digest(source.read_bytes()) != key:
            raise _invalid()
        self._link_file(source, target)

    @staticmethod
    def _link_file(source, target):
        try:
            os.link(source, target)
        except OSError:
            shutil.copyfile(source, target)

    def link_image(self, pixels, target):
        key = image_key(pixels)
        blob = self.root/(key+'.tif')
        self._publish(blob, lambda p: tifffile.imwrite(p, pixels, metadata={'axes':'YX'}))
        if image_key(tifffile.memmap(blob, mode='r')) != key:
            raise _invalid()
        self._link_file(blob, target)
        return key


class FeedbackHistory:
    """Every snapshot publishes the event sequence and the current object/decision heads together."""

    def __init__(self):
        self.events = []
        self.by_id = {}
        self.generated = {}
        self.attempts = {}
        self.results = {}
        self.false_positives = []
        self.pending_blobs = {}
        self.store = None
        self.parent_digest = None

    def mask(self, pixels):
        data = packed_mask(pixels)
        key = _digest(data)
        self.pending_blobs.setdefault(key, data)
        return key

    def read_mask(self, key, shape):
        if key in self.pending_blobs:
            return unpack_mask(self.pending_blobs[key], key, shape)
        if self.store is None:
            raise _invalid()
        return self.store.read_mask(key, shape)

    def _append(self, event):
        if not isinstance(event, dict) or not isinstance(event.get('kind'), str):
            raise _invalid()
        ident = event.get('id')
        if not isinstance(ident, str) or str(uuid.UUID(ident)) != ident or ident in self.by_id:
            raise _invalid()
        if event['kind'] == 'generated':
            attempt = self.by_id.get(event.get('attempt_id'), {})
            if (event['proposal_id'] in self.generated or attempt.get('kind') != 'attempt'
                    or attempt.get('request_id') != event.get('request_id')):
                raise _invalid()
            self.generated[event['proposal_id']] = event
        if event['kind'] == 'attempt':
            self.attempts[event['request_id']] = event
        elif event['kind'] == 'prediction_returned':
            self.results[event['request_id']] = event
        self.by_id[ident] = event
        self.events.append(event)
        return ident

    def append(self, kind, **fields):
        return self._append(dict(id=str(uuid.uuid4()), kind=kind, time=timestamp(), **deepcopy(fields)))

    def stage(self, store, staged, *, session_id, native_key, valid_key):
        if self.store is not None and self.store.root != store.root:
            # A reopened session can also be explicitly saved into another project.
            for key in self.mask_keys():
                if key not in self.pending_blobs:
                    store.put_packed(key, (self.store.root/(_key(key)+'.mask')).read_bytes())
        for key, data in self.pending_blobs.items():
            store.put_packed(key, data)
        # A copied annotation directory is independently replayable, including old
        # proposals/revisions that cannot be reconstructed from today's object masks.
        local = staged/'feedback_masks'
        local.mkdir()
        for key in self.mask_keys() | {valid_key}:
            store.link_mask(key, local/(key+'.mask'))
        doc = dict(schema_version=3, parent_sha256=self.parent_digest, session_id=session_id,
                   native_image_sha256=native_key, valid_sha256=valid_key, events=self.events,
                   false_positives=self.false_positives)
        data = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf8')
        (staged/'feedback.json').write_bytes(data)
        return _digest(data)

    def mask_keys(self):
        keys = set()
        for event in self.events:
            for field in ('p0', 'target', 'ignore', 'valid', 'coverage'):
                if field in event:
                    keys.add(_key(event[field]))
            for field in ('parent_masks', 'child_masks'):
                keys.update(_key(value) for value in event.get(field, []))
        return keys

    def published(self, store, digest):
        self.store = store
        self.parent_digest = digest
        self.pending_blobs.clear()

    @classmethod
    def load(cls, annotation, digest, shape, *, session_id, native_key, valid_key):
        data = (annotation/'feedback.json').read_bytes()
        if _digest(data) != _key(digest):
            raise _invalid()
        doc = json.loads(data)
        if (type(doc.get('schema_version')) is not int or doc['schema_version'] not in (1, 2, 3)
                or not isinstance(doc.get('events'), list)
                or not isinstance(doc.get('false_positives'), list)):
            raise _invalid()
        if (doc['schema_version'] >= 2 or 'session_id' in doc) and (
                doc.get('session_id') != session_id or doc.get('native_image_sha256') != native_key
                or doc.get('valid_sha256') != valid_key):
            raise _invalid()
        result = cls()
        managed = (len(annotation.parents) >= 4 and annotation.parent.name in ('Training', 'Microscopy')
                   and annotation.parents[2].name == 'annotations')
        shared = ContentStore(annotation.parents[3]/'segmentation_feedback'/'blobs') if managed else None
        if doc['schema_version'] >= 3:
            store = ContentStore(annotation/'feedback_masks')
            if shared is not None:
                image = shared.root/(_key(native_key)+'.tif')
                if image.exists() and not image.samefile(annotation/'image.tif') and image_key(tifffile.memmap(image, mode='r')) != native_key:
                    raise _invalid()
        elif shared is not None:
            # Older project copies kept mask files only in the project-wide store.
            store = shared
        else:
            raise _invalid()
        result.published(store, digest)
        for event in doc['events']:
            result._append(event)
        keys = result.mask_keys()
        if doc['schema_version'] >= 3:
            keys.add(_key(valid_key))
        for key in keys:
            store.read_mask(key, shape)
            if shared is not None and shared is not store:
                reference = shared.root/(key+'.mask')
                if reference.exists() and not reference.samefile(store.root/(key+'.mask')):
                    shared.read_mask(key, shape)
        for ident in doc['false_positives']:
            if result.by_id.get(ident, {}).get('kind') != 'false_positive':
                raise _invalid()
        result.false_positives = list(doc['false_positives'])
        return result
