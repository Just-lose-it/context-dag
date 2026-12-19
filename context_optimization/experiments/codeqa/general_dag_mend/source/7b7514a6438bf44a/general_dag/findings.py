"""Indexed summary findings, immutable evidence and explicit, audited repairs.

States annotate records; no record or trajectory is masked. Versions and IDs
are owned by this store, while semantic judgments remain the caller's job.
"""
from copy import deepcopy

STATES = ('supported', 'uncertain', 'withdrawn')


class Findings:
    def __init__(self):
        self.items = {}
        self.evidence = {}
        self.updates = []
        self.seen = {}
        self.visible_evidence = {}

    def observe(self, actor, observation_id, tool, arguments, result):
        self.evidence[observation_id] = deepcopy(dict(
            observation_id=observation_id, node_id=actor, tool=tool,
            arguments=arguments, result=result))
        self.visible_evidence.setdefault(actor, set()).add(observation_id)

    def expose(self, actor, items):
        seen = self.seen.setdefault(actor, {})
        for item in items:
            seen[item['item_id']] = item['revision']

    def current_summary(self, summary):
        value = deepcopy(summary)
        value['observations'] = [deepcopy(self.items[r['item_id']])
                                 for r in summary['observations']]
        return value

    @staticmethod
    def ids(value, label):
        if (not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value)
                or len(value) != len(set(value))):
            raise ValueError(label + ' must be a list of distinct IDs')
        return value

    def validate_refs(self, actor, refs):
        self.ids(refs, 'evidence_refs')
        if not refs or any(r not in self.visible_evidence.get(actor, set()) for r in refs):
            raise ValueError('evidence_refs must be nonempty and use available original evidence IDs. Invalid IDs: ' + repr([r for r in refs if r not in self.visible_evidence.get(actor, set())]) + '. Control receipts (set_subgoal/spawn/yield/mend/read_dag) are not source evidence; omit process-only findings.')

    def archive(self, actor, summary):
        if not isinstance(summary, dict) or set(summary) != {'status', 'observations', 'unresolved'}:
            raise ValueError('Summary requires status, observations and unresolved')
        if summary['status'] not in ('achieved', 'blocked', 'incomplete'):
            raise ValueError('Invalid summary status')
        if not isinstance(summary['unresolved'], list) or any(not isinstance(x, str) for x in summary['unresolved']):
            raise ValueError('unresolved must contain strings')
        if not isinstance(summary['observations'], list):
            raise ValueError('observations must be a list')
        pending = []
        superseded = set()
        for index, record in enumerate(summary['observations'], 1):
            required = {'observation', 'kind', 'state', 'evidence_refs', 'depends_on', 'supersedes'}
            if not isinstance(record, dict) or set(record) != required:
                raise ValueError('Each finding requires ' + ', '.join(sorted(required)))
            if not isinstance(record['observation'], str) or not record['observation'].strip():
                raise ValueError('Finding text must be nonempty')
            if record['kind'] not in ('observation', 'interpretation') or record['state'] not in STATES:
                raise ValueError('Invalid finding kind or state')
            self.validate_refs(actor, record['evidence_refs'])
            deps = self.ids(record['depends_on'], 'depends_on')
            if any(d not in self.seen.get(actor, {}) for d in deps):
                raise ValueError('Dependencies must reference previously visible findings')
            target = record['supersedes']
            if target is not None:
                if not isinstance(target, str) or target not in self.items:
                    raise ValueError('Unknown supersedes target')
                if (target in superseded or self.items[target]['state'] != 'withdrawn'
                        or any(i['supersedes'] == target for i in self.items.values())
                        or not any(u['actor'] == actor and u['item_id'] == target and u['state'] == 'withdrawn'
                                   and u['revision'] == self.items[target]['revision'] for u in self.updates)):
                    raise ValueError('supersedes requires this node\'s current, unlinked withdrawal receipt')
                superseded.add(target)
                todo, reached = list(deps), set()
                while todo:
                    dep = todo.pop()
                    if dep == target:
                        raise ValueError('Replacement cannot require its withdrawn predecessor')
                    if dep not in reached:
                        reached.add(dep)
                        todo.extend(self.items[dep]['depends_on'])
            item = dict(deepcopy(record), item_id=f'{actor}:S{index}', revision=1, node_id=actor)
            if item['item_id'] in self.items:
                raise ValueError('Node already archived')
            if item['state'] == 'supported' and any(self.items[d]['state'] != 'supported' for d in deps):
                item['state'] = 'uncertain'
            pending.append(item)
        # Publish only after the entire summary validates.
        for item in pending:
            self.items[item['item_id']] = item
        value = deepcopy(summary)
        value['observations'] = deepcopy(pending)
        return value

    def receipts(self, actor):
        return deepcopy([u for u in self.updates if u['actor'] == actor])

    def chain(self, actor, ids, allowed_nodes):
        self.ids(ids, 'item_ids')
        if not ids or any(i not in self.items or self.items[i]['node_id'] not in allowed_nodes for i in ids):
            raise ValueError('Only archived, visible findings can be queried')
        reached = set()
        todo = list(ids)
        while todo:
            key = todo.pop()
            if key in reached:
                continue
            item = self.items[key]
            if item['node_id'] not in allowed_nodes:
                continue
            reached.add(key)
            todo.extend(item['depends_on'])
            if item['supersedes']:
                todo.append(item['supersedes'])
            todo.extend(i['item_id'] for i in self.items.values() if i['supersedes'] == key)
        rows = [deepcopy(i) for k, i in self.items.items() if k in reached]
        evidence_ids = set(r for i in rows for r in i['evidence_refs'])
        updates = [u for u in self.updates if u['item_id'] in reached]
        evidence_ids.update(r for u in updates for r in u['evidence_refs'])
        affected = [deepcopy(i) for i in self.items.values()
                    if i['node_id'] in allowed_nodes and set(i['depends_on']) & reached]
        self.expose(actor, rows + affected)
        self.visible_evidence.setdefault(actor, set()).update(evidence_ids)
        return dict(items=[i for i in rows if i['item_id'] in ids],
                    dependencies=[i for i in rows if i['item_id'] not in ids],
                    evidence=[deepcopy(self.evidence[e]) for e in self.evidence if e in evidence_ids],
                    updates=deepcopy(updates),
                    replacements=[dict(item_id=i['supersedes'], replacement_id=i['item_id'])
                                  for i in rows if i['supersedes']],
                    affected_items=affected)

    def mend(self, actor, args, allowed_nodes):
        required = {'item_id', 'state', 'reason', 'evidence_refs'}
        if not isinstance(args, dict) or not required <= set(args) or set(args) - required - {'replacement_id'}:
            raise ValueError('mend requires item_id, state, reason, evidence_refs; replacement_id is optional')
        key = args['item_id']
        if not isinstance(key, str) or key not in self.items or self.items[key]['node_id'] not in allowed_nodes:
            raise ValueError('Unknown or unavailable finding')
        item = self.items[key]
        if self.seen.get(actor, {}).get(key) != item['revision']:
            return dict(error='stale_finding', message='Read the current evidence chain before retrying.',
                        current=deepcopy(item))
        if args['state'] not in STATES or not isinstance(args['reason'], str) or not args['reason'].strip():
            raise ValueError('A valid state and nonempty reason are required')
        self.validate_refs(actor, args['evidence_refs'])
        replacement = args.get('replacement_id')
        linked = [i for i in self.items.values() if i['supersedes'] == key]
        if linked and args['state'] != 'withdrawn':
            raise ValueError('A replaced finding remains withdrawn; review its successor instead')
        if replacement is not None:
            if (not isinstance(replacement, str) or replacement not in self.items or replacement == key
                    or self.items[replacement]['node_id'] not in allowed_nodes
                    or self.seen.get(actor, {}).get(replacement) != self.items[replacement]['revision']):
                raise ValueError('Read an existing replacement finding first')
            other = self.items[replacement]
            if args['state'] != 'withdrawn' or other['state'] == 'withdrawn' or other['supersedes'] not in (None, key):
                raise ValueError('Replacement must be current and have no different predecessor')
            if linked and linked[0]['item_id'] != replacement:
                raise ValueError('Finding already has a successor')
            # A replacement cannot require the proposition it withdraws, directly or indirectly.
            todo, reached = [replacement], set()
            while todo:
                dep = todo.pop()
                if dep == key:
                    raise ValueError('Replacement depends on the withdrawn finding')
                if dep not in reached:
                    reached.add(dep); todo.extend(self.items[dep]['depends_on'])
        if args['state'] == 'supported' and any(self.items[d]['state'] != 'supported' for d in item['depends_on']):
            raise ValueError('Necessary dependencies must be supported before restoring support')
        item['state'] = args['state']
        item['revision'] += 1
        if replacement is not None and self.items[replacement]['supersedes'] is None:
            self.items[replacement]['supersedes'] = key
            self.items[replacement]['revision'] += 1
        receipt = dict(update_id=f'U{len(self.updates)+1}', actor=actor, item_id=key,
                       revision=item['revision'], state=item['state'], reason=args['reason'],
                       evidence_refs=list(args['evidence_refs']), replacement_id=replacement)
        self.updates.append(receipt)
        affected = []
        queue = [key] if item['state'] != 'supported' else []
        while queue:
            parent = queue.pop()
            for child in self.items.values():
                if parent in child['depends_on'] and child['state'] == 'supported':
                    child['state'] = 'uncertain'; child['revision'] += 1
                    affected.append(deepcopy(child)); queue.append(child['item_id'])
                    self.updates.append(dict(update_id=f'U{len(self.updates)+1}', actor='runtime',
                                             item_id=child['item_id'], revision=child['revision'],
                                             state='uncertain', reason=f'Necessary dependency {parent} changed.',
                                             evidence_refs=[], replacement_id=None))
        visible_affected = [i for i in affected if i['node_id'] in allowed_nodes]
        shown = [deepcopy(item)] + visible_affected
        if replacement is not None:
            shown.append(deepcopy(self.items[replacement]))
        self.expose(actor, shown)
        return dict(receipt=deepcopy(receipt), current=deepcopy(item), affected_items=visible_affected,
                    replacement=deepcopy(self.items.get(replacement)))
