"""Export recorded annotation gestures from immutable draft feedback journals."""
from collections import Counter
import csv
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import UUID

from .export_safety import require_export_folder
from .storage_names import filesystem_path


_SHA256 = re.compile(r'[0-9a-f]{64}')
_VERSION = re.compile(r'Annotation_[0-9]{3,}')
_MAX_JSON_BYTES = 64 * 1024 * 1024
_JOURNAL_KINDS = {'annotation_effort', 'attempt', 'generated', 'prediction_returned'}
_MASK_ACTIONS = ('create_object', 'paint', 'erase', 'contour', 'split_preview', 'split', 'merge', 'delete',
                 'undo', 'redo', 'ignore', 'unignore')
_SHAPE_MUTATIONS = {'paint', 'erase', 'contour', 'split', 'merge', 'undo', 'redo',
                    'crossing_flag', 'coverage_invalidated'}
_CONTOUR_ACTIONS = {'contour_click': 'contour_clicks', 'contour_undo': 'contour_undo_actions',
                    'contour_clear': 'contour_clear_actions', 'contour_remove': 'contour_remove_actions',
                    'contour_close': 'contour_close_actions'}
_PROMPT_ACTIONS = {'point_add', 'point_remove', 'point_remove_miss', 'point_invalid', 'point_clear',
                   'box_set', 'box_invalid', 'request', 'request_blocked', 'request_invalid', 'cancel_request'}
_OUTCOMES = {'accept': 'accepted', 'confirm_shape': 'shape_confirmed', 'reject': 'rejected',
             'false_positive': 'false_positive', 'abandon': 'abandoned', 'delete': 'deleted',
             'split': 'replaced', 'merge': 'replaced', 'replaced': 'replaced'}
_ACTION_COLUMNS = {
    'point_remove': 'point_remove_clicks', 'point_remove_miss': 'point_remove_miss_clicks',
    'point_clear': 'point_clear_actions', 'point_invalid': 'point_invalid_clicks',
    'box_set': 'box_set_actions', 'box_invalid': 'box_invalid_actions',
    'request_invalid': 'invalid_run_clicks', 'request_blocked': 'blocked_run_actions',
    'cancel_request': 'cancel_request_clicks',
    'box_cancel': 'box_cancel_actions', 'gesture_cancel': 'gesture_cancel_actions',
    'accept': 'accept_actions', 'confirm_shape': 'confirm_shape_actions', 'reject': 'reject_actions',
    'false_positive': 'false_positive_actions', 'missed_object': 'missed_object_actions',
    'contour_release': 'contour_release_events', **_CONTOUR_ACTIONS,
    **{action: f'{action}_actions' for action in _MASK_ACTIONS},
}
_MODEL_FIELDS = ('backend', 'profile', 'checkpoint_sha256', 'decoder_sha256', 'config_sha256',
                 'processor_sha256', 'candidate_run', 'candidate_dataset', 'device', 'requested_device')
_SOURCE_COLUMNS = ('source_id', 'source_name', 'experiment_id', 'dataset_id', 'tile_name',
                   'pixel_source', 'channel', 'plane')
_COLUMNS = ('project_name', 'project_file', 'session_id', 'effort_id', 'record_scope', 'target_scope',
            'comparison_key', 'region_key', 'target_kind', *_SOURCE_COLUMNS,
            'local_x', 'local_y', 'width', 'height', 'source_x', 'source_y',
            'image_fingerprint', 'native_image_sha256', 'valid_sha256', 'mode', 'model_kind',
            *_MODEL_FIELDS, 'object_id', 'proposal_id', 'object_ids_json', 'proposal_ids_json', 'parent_effort_ids_json',
            'status', 'outcome_reason', 'started_at', 'ended_at', 'last_event_at', 'wall_seconds',
            'active_seconds', 'gesture_seconds', 'recorded_actions', 'point_positive_clicks', 'point_negative_clicks',
            *_ACTION_COLUMNS.values(), 'run_button_clicks', 'run_requests', 'auto_preview_requests',
            'last_request_positive_points', 'last_request_negative_points',
            'manual_edit_actions', 'mask_changed_actions',
            'mask_noop_actions', 'final_mask_changed', 'events_json', 'requests_json')


def _ordinary_path(path, accepts):
    """Inspect a managed entry without opening links, junctions or special files."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return accepts(info.st_mode) and not (getattr(info, 'st_file_attributes', 0) & 0x400)


def _version_directories(root):
    if not _ordinary_path(root, stat.S_ISDIR):
        return
    for source in sorted(root.iterdir()):
        training = source / 'Training'
        if not _ordinary_path(source, stat.S_ISDIR) or not _ordinary_path(training, stat.S_ISDIR):
            continue
        versions = (path for path in training.iterdir() if _VERSION.fullmatch(path.name))
        yield from sorted(versions, key=lambda path: int(path.name.rsplit('_', 1)[-1]))


def _owned_bytes(path, root):
    if not _ordinary_path(path, stat.S_ISREG) or not path.resolve(strict=True).is_relative_to(root):
        raise ValueError('Unmanaged annotation file')
    with path.open('rb') as stream:
        data = stream.read(_MAX_JSON_BYTES + 1)
    if len(data) > _MAX_JSON_BYTES:
        raise ValueError('Annotation metadata exceeds the supported size')
    return data


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _identifier(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def _digest(value):
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _invalid_constant(_value):
    raise ValueError('Non-finite annotation metadata')


def _finite_number(value):
    return type(value) in (int, float) and 0 <= value < math.inf


def _decode(data):
    def parse_float(text):
        result = float(text)
        if not math.isfinite(result):
            _invalid_constant(text)
        return result

    document = json.loads(data.decode('utf-8'), parse_float=parse_float, parse_constant=_invalid_constant)
    if not isinstance(document, dict):
        raise ValueError('Invalid annotation metadata')
    return document


def _selected_events(document):
    for event in document['events']:
        if not isinstance(event, dict) or not isinstance(event.get('kind'), str):
            raise ValueError('Invalid feedback event')
        if event['kind'] not in _JOURNAL_KINDS:
            continue
        if not _identifier(event.get('id')):
            raise ValueError('Invalid feedback event identity')
        if event['kind'] == 'annotation_effort':
            if (not _identifier(event.get('effort_id')) or not isinstance(event.get('action'), str)
                    or not event['action']):
                raise ValueError('Invalid effort event')
        elif not isinstance(event.get('request_id'), str) or not event['request_id']:
            raise ValueError('Invalid request identity')
        yield event


def _read_journals(project):
    root = filesystem_path(Path(project.workspace).resolve(strict=True) / 'annotations')
    sessions = {}
    contexts = {}
    seen_digests = {}
    skipped = 0
    for version in _version_directories(root):
        try:
            if not _ordinary_path(version, stat.S_ISDIR):
                raise ValueError('Unmanaged annotation version')
            manifest = _decode(_owned_bytes(version / 'annotation.json', root))
            if 'feedback_sha256' not in manifest:
                continue
            session_id = manifest.get('id')
            digest = manifest['feedback_sha256']
            native = manifest.get('native_image_sha256')
            if (type(manifest.get('schema_version')) is not int or manifest['schema_version'] != 1
                    or not _identifier(session_id) or not _digest(digest) or not _digest(native)
                    or not _digest(manifest.get('image_fingerprint')) or not isinstance(manifest.get('context'), dict)):
                raise ValueError('Invalid annotation manifest')
            data = _owned_bytes(version / 'feedback.json', root)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('Annotation feedback hash mismatch')
            if digest in seen_digests:
                if seen_digests[digest] != (session_id, native):
                    raise ValueError('Annotation feedback is attached to a different region')
                continue
            journal = _decode(data)
            schema = journal.get('schema_version')
            if type(schema) is not int or schema not in (1, 2, 3) or not isinstance(journal.get('events'), list):
                raise ValueError('Unsupported annotation feedback')
            if (schema >= 2 or 'session_id' in journal) and (
                    journal.get('session_id') != session_id or journal.get('native_image_sha256') != native
                    or not _digest(journal.get('valid_sha256'))):
                raise ValueError('Annotation feedback region mismatch')
            history = sessions.get(session_id, {})
            new_events = {}
            for event in _selected_events(journal):
                event_id = event['id']
                if event_id in history:
                    if history[event_id] != event:
                        raise ValueError('Conflicting feedback event identity')
                elif event_id not in new_events:
                    new_events[event_id] = event
                else:
                    raise ValueError('Duplicate feedback event identity')
            seen_digests[digest] = (session_id, native)
            region = {key: manifest.get(key) for key in ('context', 'image_fingerprint', 'native_image_sha256', 'shape')}
            region['valid_sha256'] = journal.get('valid_sha256')
            for event_id, event in new_events.items():
                if event['kind'] == 'annotation_effort':
                    contexts.setdefault((session_id, event['effort_id']), region)
            if history or any(event['kind'] == 'annotation_effort' for event in new_events.values()):
                history.update(new_events)
                sessions[session_id] = history
        except (OSError, ValueError, RecursionError):
            skipped += 1
    return sessions, contexts, skipped


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _text(value):
    return value if isinstance(value, str) else ''


def _coordinates(value):
    return value if isinstance(value, list) and all(type(part) is int for part in value) else []


def _source_fields(manifest):
    context = manifest['context']
    target = _mapping(context.get('target'))
    local = _coordinates(context.get('local_bounds', context.get('bounds')))
    offset = _coordinates(context.get('source_offset'))
    row = {key: context.get(key) for key in _SOURCE_COLUMNS}
    kind = _text(target.get('kind'))
    row.update(target_kind=kind, image_fingerprint=manifest['image_fingerprint'],
               native_image_sha256=manifest['native_image_sha256'], valid_sha256=manifest.get('valid_sha256'))
    if not row['pixel_source'] and kind in ('source', 'tile'):
        row['pixel_source'] = target.get('pixel_source') or ('original' if kind == 'source' else 'active')
    if len(local) == 4:
        x, y, end_x, end_y = local
        row.update(local_x=x, local_y=y, width=end_x - x, height=end_y - y)
        if len(offset) != 2 and kind == 'source':
            offset = [x, y]
    else:
        shape = _coordinates(manifest.get('shape'))
        if len(shape) == 2:
            row.update(height=shape[0], width=shape[1])
    if len(offset) == 2:
        row.update(source_x=offset[0], source_y=offset[1])
    # The image fingerprint includes storage paths. A copied project can still
    # match its original acquisition and exact native/valid region.
    region_parts = [row.get(key) for key in ('source_id', 'dataset_id', 'tile_name', 'pixel_source',
                    'channel', 'plane', 'local_x', 'local_y', 'source_x', 'source_y', 'width', 'height',
                    'native_image_sha256', 'valid_sha256')]
    row['region_key'] = hashlib.sha256(_json(region_parts).encode('utf-8')).hexdigest()
    return row


def _instant(value):
    try:
        result = datetime.fromisoformat(_text(value).replace('Z', '+00:00'))
        return result if result.utcoffset() is not None else None
    except ValueError:
        return None


def _time_fields(events, start, end):
    first = _instant(start.get('time'))
    last = _instant(end.get('time'))
    elapsed = (last - first).total_seconds() if first and last else None
    active = next((event['active_ms'] / 1000 for event in reversed(events)
                   if _finite_number(event.get('active_ms'))), None)
    durations = [event['duration_ms'] for event in events if _finite_number(event.get('duration_ms'))]
    return dict(started_at=_text(start.get('time')), ended_at=_text(end.get('time')),
                last_event_at=_text(events[-1].get('time')), active_seconds=active,
                gesture_seconds=(sum(durations) / 1000) if durations else None,
                wall_seconds=elapsed if elapsed is not None and elapsed >= 0 else None)


def _model_fields(provenance):
    result = {key: _text(provenance.get(key)) for key in _MODEL_FIELDS}
    execution = _mapping(provenance.get('execution'))
    result['requested_device'] = _text(execution.get('requested_device')) or result['device']
    result['device'] = _text(execution.get('actual_device')) or result['device']
    return result


def _requests(events, attempts, results, generated):
    request_events = {}
    related_ids = {}
    for event in events:
        request_id = _text(event.get('source_request_id')) or generated.get(_text(event.get('proposal_id')))
        if request_id:
            related_ids[request_id] = None
        if event['action'] == 'request' and _text(event.get('request_id')):
            request_id = event['request_id']
            related_ids[request_id] = None
            request_events.setdefault(request_id, event)
    requests = []
    for request_id in related_ids:
        event = request_events.get(request_id, {})
        attempt = attempts.get(request_id, {})
        result = results.get(request_id, {})
        provenance = {**_mapping(event.get('provenance')), **_mapping(attempt.get('provenance'))}
        requests.append(dict(request_id=request_id, invoked_in_effort=request_id in request_events,
                             status=_text(attempt.get('status')), mode=attempt.get('mode', event.get('mode')),
                             trigger=event.get('trigger'), request_key=attempt.get('request_key'),
                             points=provenance.get('points'), box=provenance.get('box'),
                             result_count=result.get('result_count'), presented=result.get('presented'),
                             inference_seconds=_mapping(provenance.get('timings_seconds')).get('request_total'),
                             **_model_fields(provenance)))
    return requests


def _row_model(start, requests):
    def shared(key):
        values = {request[key] for request in requests}
        return next(iter(values)) if len(values) == 1 else ''

    fallback = _model_fields(start)
    if not start.get('source_request_id'):
        fallback['device'] = ''
    row = {key: shared(key) for key in _MODEL_FIELDS} if requests else fallback
    # A request record without verified model metadata can still have a selected profile.
    if requests and all(not request['profile'] for request in requests):
        row['profile'] = fallback['profile']
    identities = requests or [fallback]
    kinds = {'candidate' if item['candidate_run'] else 'configured_checkpoint'
             for item in identities if item['candidate_run'] or item['checkpoint_sha256']}
    row['model_kind'] = 'mixed' if len(kinds) > 1 else next(iter(kinds), '')
    return row


def _ids(events, fields):
    identities = {}
    for event in events:
        for field in fields:
            values = event.get(field)
            for item in values if isinstance(values, list) else [values]:
                if _text(item):
                    identities[item] = None
    return list(identities)


def _changed(event):
    return event.get('changed', event.get('mask_changed'))


def _point_count(points, label):
    if not isinstance(points, list):
        return None
    return sum(isinstance(point, list) and len(point) == 3 and point[2] == label for point in points)


def _outcome(events):
    status = 'draft'
    decision = {}
    for event in events:
        action = event['action']
        if action in _OUTCOMES:
            decision = event
            status = _OUTCOMES[action]
        elif action == 'state_restored':
            decision = event
            if event.get('false_positive'):
                status = 'false_positive'
            elif event.get('shape_reviewed'):
                status = 'shape_confirmed'
            elif event.get('object_present'):
                status = 'shape_review_required'
            else:
                status = 'draft' if event.get('proposal_present') else 'inactive'
        elif action in ('undo', 'redo') and event.get('shape_reviewed') is True:
            decision = event
            status = 'shape_confirmed'
        elif (status in ('replaced', 'deleted') and action in ('undo', 'redo')
              and event.get('shape_reviewed') is False):
            decision = {}
            status = 'draft'
        elif status == 'shape_confirmed' and action in _SHAPE_MUTATIONS and (
                _changed(event) is True or event.get('shape_reviewed') is False):
            decision = {}
            status = 'shape_review_required'
    final_mask = decision.get('mask_changed') if status == 'shape_confirmed' else None
    return status, decision, final_mask


def _effort_row(project, session_id, effort_id, manifest, events, attempts, results, generated):
    start = next((event for event in events if event['action'] == 'started'), {})
    status, outcome, final_mask = _outcome(events)
    counts = Counter(event['action'] for event in events)
    edits = [event for event in events if event['action'] in _MASK_ACTIONS]
    object_ids = _ids(events, ('object_id', 'parent_object_ids', 'child_object_ids', 'affected_object_ids', 'object_ids'))
    proposal_ids = _ids(events, ('proposal_id', 'proposal_ids'))
    requests = _requests(events, attempts, results, generated)
    invoked = [request for request in requests if request['invoked_in_effort']]
    last_points = invoked[-1].get('points') if invoked else None
    blocked_clicks = sum(event['action'] in ('request_blocked', 'request_invalid') and event.get('trigger') == 'button'
                         for event in events)
    target_scope = ('object' if object_ids else 'proposal' if proposal_ids else
                    'prompt' if _PROMPT_ACTIONS.intersection(counts) else 'region')
    return dict(
        project_name=project.name, project_file=str(project.path), session_id=session_id, effort_id=effort_id,
        record_scope='saved_effort_events', target_scope=target_scope,
        comparison_key=_text(start.get('comparison_key')), mode=_text(start.get('mode')),
        object_id=next((_text(event['object_id']) for event in reversed(events) if _text(event.get('object_id'))), ''),
        proposal_id=next((_text(event['proposal_id']) for event in reversed(events)
                          if _text(event.get('proposal_id'))), ''),
        object_ids_json=_json(object_ids), proposal_ids_json=_json(proposal_ids),
        parent_effort_ids_json=_json(_ids(events, ('parent_effort_ids',))),
        status=status, outcome_reason=_text(outcome.get('reason')),
        recorded_actions=len(events) - counts['started'] - counts['state_restored'], run_requests=len(invoked),
        run_button_clicks=blocked_clicks + sum(request.get('trigger') == 'button' for request in invoked),
        auto_preview_requests=sum(request.get('trigger') == 'auto_preview' for request in invoked),
        last_request_positive_points=_point_count(last_points, 1),
        last_request_negative_points=_point_count(last_points, 0),
        point_positive_clicks=sum(event['action'] == 'point_add' and type(event.get('label')) is int
                                  and event['label'] == 1 for event in events),
        point_negative_clicks=sum(event['action'] == 'point_add' and type(event.get('label')) is int
                                  and event['label'] == 0 for event in events),
        manual_edit_actions=len(edits) + sum(counts[action] for action in _CONTOUR_ACTIONS),
        mask_changed_actions=sum(_changed(event) is True for event in edits),
        mask_noop_actions=sum(_changed(event) is False for event in edits),
        final_mask_changed=_json(final_mask) if type(final_mask) is bool else None,
        events_json=_json(events), requests_json=_json(requests),
        **{column: counts[action] for action, column in _ACTION_COLUMNS.items()},
        **_time_fields(events, start, outcome), **_source_fields(manifest), **_row_model(start, requests))


def _rows(project, sessions, contexts):
    for session_id, journal in sessions.items():
        efforts = {}
        attempts = {}
        results = {}
        generated = {}
        for event in journal.values():
            match event['kind']:
                case 'annotation_effort':
                    efforts.setdefault(event['effort_id'], []).append(event)
                case 'attempt':
                    attempts[event['request_id']] = event
                case 'prediction_returned':
                    results[event['request_id']] = event
                case 'generated':
                    if _text(event.get('proposal_id')):
                        generated[event['proposal_id']] = event['request_id']
        for effort_id, events in efforts.items():
            yield _effort_row(project, session_id, effort_id, contexts[session_id, effort_id], events,
                              attempts, results, generated)


def _csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def _publish_csv(staged, target):
    for index in range(1, 100000):
        candidate = target if index == 1 else target.with_name(f'{target.stem}_{index:03d}{target.suffix}')
        try:
            if os.name == 'nt':
                # Windows rename fails when the destination already exists.
                os.rename(staged, filesystem_path(candidate))
            else:
                os.link(staged, candidate)
        except FileExistsError:
            continue
        return candidate
    raise FileExistsError('No unused CSV filename is available')


def export_annotation_effort(project, destination: Path) -> dict:
    """Export saved effort events without opening native images or mask blobs."""
    sessions, contexts, skipped = _read_journals(project)
    destination = Path(destination)
    if destination.suffix.casefold() != '.csv':
        destination = destination.with_name(destination.name + '.csv')
    destination = require_export_folder(destination.parent, project=project) / destination.name
    staged = None
    count = 0
    try:
        with tempfile.NamedTemporaryFile(dir=filesystem_path(destination.parent), prefix='.effort-',
                                         mode='w', encoding='utf-8-sig', newline='', delete=False) as stream:
            staged = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=_COLUMNS)
            writer.writeheader()
            for row in _rows(project, sessions, contexts):
                writer.writerow({key: _csv_cell(value) for key, value in row.items()})
                count += 1
        require_export_folder(destination.parent, project=project)
        path = _publish_csv(staged, destination)
        return dict(path=path, rows=count, skipped_versions=skipped)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
