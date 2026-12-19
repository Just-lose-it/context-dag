"""Four-field findings, immutable source results and basic state corrections."""
from copy import deepcopy

STATES = ('supported', 'uncertain', 'withdrawn')


class Findings:
    def __init__(self):
        self.items = {}
        self.evidence = {}
        self.updates = []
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

    def receipts(self, actor):
        return deepcopy([row for row in self.updates if row['actor'] == actor])

    def chain(self, actor, ids, allowed_nodes):
        self.ids(ids, 'item_ids')
        if not ids or any(key not in self.items or self.owner(key) not in allowed_nodes for key in ids):
            raise ValueError('Only archived, visible findings can be queried')
        rows = [deepcopy(self.items[key]) for key in ids]
        updates = [update for update in self.updates if update['item_id'] in ids]
        refs = {ref for item in rows for ref in item['evidence_refs']}
        refs.update(ref for update in updates for ref in update['evidence_refs'])
        self.expose(actor, rows)
        self.visible_evidence.setdefault(actor, set()).update(refs)
        return dict(items=rows,
                    evidence=[deepcopy(value) for key, value in self.evidence.items() if key in refs],
                    updates=deepcopy(updates))

    def mend(self, actor, args, allowed_nodes):
        if not isinstance(args, dict) or set(args) != {'item_id', 'state', 'reason', 'evidence_refs'}:
            raise ValueError('mend requires only item_id, state, reason and evidence_refs')
        key = args['item_id']
        if (not isinstance(key, str) or key not in self.items or self.owner(key) not in allowed_nodes
                or key not in self.seen.get(actor, set())):
            raise ValueError('Read an available finding before correcting it')
        if args['state'] not in STATES or not isinstance(args['reason'], str) or not args['reason'].strip():
            raise ValueError('A valid state and nonempty reason are required')
        self.validate_refs(actor, args['evidence_refs'])
        self.items[key]['state'] = args['state']
        receipt = dict(actor=actor, **deepcopy(args))
        self.updates.append(receipt)
        return dict(receipt=deepcopy(receipt), current=deepcopy(self.items[key]))
