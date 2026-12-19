"""Explicit recovery of an interrupted run using an exact recorded prefix."""
from copy import deepcopy
import json
from pathlib import Path
from context_optimization.experiment_support.client import Client, write


class RecoveryClient(Client):
    def __init__(self, key, config, out, source):
        super().__init__(key, config, out)
        self.source = Path(source)
        self.prefix = sorted((self.source / 'provider').glob('call_[0-9][0-9][0-9].json'))
        trajectory = self.source / 'trajectory.json'
        if trajectory.exists():
            # A provider response can be saved before structured decoding fails.
            # Replay only the prefix the runtime actually accepted; preserve the
            # rejected raw response in its original directory and request anew.
            accepted = len(json.loads(trajectory.read_text(encoding='utf-8'))['requests'])
            self.prefix = self.prefix[:accepted]
        self.replayed = 0

    def call(self, payload, label):
        if self.replayed >= len(self.prefix):
            return super().call(payload, label)
        path = self.prefix[self.replayed]
        saved = json.loads(path.read_text(encoding='utf-8'))
        if payload != saved['request']:
            raise ValueError('Recovery request differs from frozen prefix at ' + path.name)
        record = deepcopy(saved)
        record['replayed_from'] = str(path.resolve())
        write(self.out / (label + '.json'), record)
        response = record['response']
        self.calls.append(dict(label=label, model=response.get('model'), usage=response.get('usage'),
                               finish_reason=response['choices'][0].get('finish_reason'),
                               elapsed_seconds=0, replayed_from=str(path.resolve())))
        self.replayed += 1
        write(self.out / 'usage.json', self.calls)
        return deepcopy(response['choices'][0])
