"""Associate annotation input with a trial before an object ID exists."""
import uuid


class AnnotationEffort:
    def __init__(self, session):
        self.session = session
        self.prompt_id = None
        self.prompt_settings = None
        self.trials = {}
        self.rejected = set()
        self.requests = {}
        self.objects = {}
        self.proposals = {}
        for event in session.feedback.events:
            if event['kind'] == 'annotation_effort':
                self._index(event)

    def _index(self, event):
        ident = event['effort_id']
        action = event['action']
        if action == 'started':
            self.trials[ident] = event
            if event.get('source_request_id'):
                self.requests[ident] = event['source_request_id']
        elif action == 'request':
            self.requests[ident] = event['request_id']
        if action in ('reject', 'false_positive'):
            self.rejected.add(ident)
        elif action in ('request', 'point_add', 'box_set'):
            self.rejected.discard(ident)
        if event.get('object_id'):
            self.objects[event['object_id']] = ident
        if event.get('proposal_id'):
            self.proposals[event['proposal_id']] = ident

    def record(self, ident, action, **details):
        event_id = self.session.feedback.append(
            'annotation_effort', effort_id=ident, action=action, **details)
        self._index(self.session.feedback.by_id[event_id])

    def _start(self, **details):
        ident = str(uuid.uuid4())
        self.record(ident, 'started', **details)
        return ident

    def prompt(self, settings, points, box):
        if self.prompt_id is None or self.prompt_settings != settings:
            self.end_prompt('settings_changed')
            backend, profile, mode, device, _, comparison_key = settings
            self.prompt_id = self._start(
                comparison_key=comparison_key, backend=backend, profile=profile, mode=mode,
                device=device, inherited_points=points, inherited_box=box)
            self.prompt_settings = settings
        return self.prompt_id

    def end_prompt(self, reason, *, accepted_effort=None):
        abandoned = (self.prompt_id is not None and self.prompt_id != accepted_effort
                     and self.prompt_id not in self.rejected)
        if abandoned:
            self.record(self.prompt_id, 'abandon', reason=reason)
        self.prompt_id = None
        self.prompt_settings = None
        return abandoned

    def replacement(self, object_id, parents):
        first = self.trials[parents[0]]
        return self._start(object_id=object_id, comparison_key=first.get('comparison_key', ''),
                           parent_effort_ids=parents, source_request_id=self.requests.get(parents[0]))

    def target(self, comparison_key, *, object_id=None, proposal_id=None, provenance=None):
        provenance = provenance or {}
        ident = self.objects.get(object_id) or self.proposals.get(proposal_id)
        if ident is None and provenance.get('mode') == 'interactive':
            candidate = provenance.get('effort_id')
            generated = self.session.feedback.generated
            request_id = generated.get(proposal_id, {}).get('request_id')
            sibling_linked = any(other_effort == candidate and other_id != proposal_id
                                 and generated.get(other_id, {}).get('request_id') == request_id
                                 for other_id, other_effort in self.proposals.items())
            if candidate in self.trials and candidate not in self.objects.values() and not sibling_linked:
                ident = candidate
        if ident is not None:
            return ident

        generated = self.session.feedback.generated.get(proposal_id, {})
        request = self.session.feedback.by_id.get(generated.get('attempt_id'), {})
        model = {key: value for key, value in request.get('provenance', {}).items()
                 if key in ('backend', 'profile', 'device', 'checkpoint_sha256', 'candidate_run')}
        return self._start(comparison_key=comparison_key, mode=request.get('mode'),
                           object_id=object_id, proposal_id=proposal_id,
                           source_request_id=generated.get('request_id'), **model)
