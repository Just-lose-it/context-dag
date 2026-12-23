"""Four-field findings, immutable source results."""
from copy import deepcopy

STATES = ('supported', 'uncertain')


class Findings:
    def __init__(self):
        self.items = {}
        self.evidence = {}
        self.seen = {}
        self.visible_evidence = {}

    @staticmethod
    def owner(identifier):
        return identifier.split(':', 1)[0]

    @staticmethod
    def ids(value, label):
        if (not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value)
                or len(value) != len(set(value))):
            raise ValueError(label + ' must be a list of distinct IDs')
        return value

    def observe(self, actor, observation_id, tool, arguments, result):
        if self.owner(observation_id) != actor or observation_id in self.evidence:
            raise ValueError('Source result IDs must be unique and belong to the recording node')
        self.evidence[observation_id] = deepcopy(dict(
            observation_id=observation_id, tool=tool, arguments=arguments, result=result))
        self.visible_evidence.setdefault(actor, set()).add(observation_id)

    def expose(self, actor, items):
        items = list(items)
        self.seen.setdefault(actor, set()).update(item['item_id'] for item in items)
        self.visible_evidence.setdefault(actor, set()).update(
            ref for item in items for ref in item['evidence_refs'] if ref in self.evidence)

    def current_summary(self, summary):
        return {'observations': [deepcopy(self.items[row['item_id']]) for row in summary['observations']]}

    def validate_refs(self, actor, refs):
        self.ids(refs, 'evidence_refs')
        if not refs or any(ref not in self.visible_evidence.get(actor, set()) for ref in refs):
            raise ValueError('evidence_refs must be nonempty and use available original tool-result IDs; control receipts are not source evidence')

    def archive(self, actor, summary):
        if not isinstance(summary, dict) or set(summary) != {'observations'}:
            raise ValueError('Summary requires only observations')
        if not isinstance(summary['observations'], list):
            raise ValueError('observations must be a list')
        pending = []
        for index, row in enumerate(summary['observations'], 1):
            if not isinstance(row, dict) or set(row) != {'observation', 'state', 'evidence_refs'}:
                raise ValueError('Each finding requires only observation, state and evidence_refs; item_id is system-assigned')
            if not isinstance(row['observation'], str) or not row['observation'].strip():
                raise ValueError('Finding text must be nonempty')
            if row['state'] not in STATES:
                raise ValueError('Invalid finding state')
            self.validate_refs(actor, row['evidence_refs'])
            item = dict(item_id=f'{actor}:S{index}', **deepcopy(row))
            if item['item_id'] in self.items:
                raise ValueError('Node already archived')
            pending.append(item)
        # No partially published summary if any observation is invalid.
        for item in pending:
            self.items[item['item_id']] = item
        return {'observations': deepcopy(pending)}

