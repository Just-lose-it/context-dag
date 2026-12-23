"""DAG World, with only its DAG-specific prompt assignment replaced; see provenance.json."""
from copy import deepcopy
from pathlib import Path
from threading import RLock
from common import write
from .exploration import Exploration

class World:
    def __init__(self, env, observation, task_type, config, output, exploration_factory=None):
        self.env, self.config, self.output = env, config, Path(output)
        self.observation, self.revision, self.owner = observation, 0, None
        self.won, self.done, self.calls = False, False, 0
        self.score = 0.0
        self.records, self.last_seen, self.lock = [], {}, RLock()
        self.task_examples = None  # Native-method prompts are supplied by the strategy.
        self.initial_observation = observation
        self.fatal = None
        self.exploration_calls, self.replay_calls = 0, 0
        self.exploration = Exploration(self, exploration_factory)

    @staticmethod
    def command(command):
        if not isinstance(command, str) or not command.strip() or '\n' in command or command.startswith('think:'):
            return None
        import re
        return command.strip() if re.fullmatch(r'(?:search|click)\[[^\r\n]+\]', command.strip()) else None

    def reserve_exploration(self, counter):
        with self.lock:
            if self.calls + self.exploration_calls + self.replay_calls >= self.config['max_environment_calls']:
                return False
            setattr(self, counter, getattr(self, counter) + 1)
            return True

    def public_state(self):
        with self.lock:
            return {'environment': 'real', 'authoritative': True,
                    'state_revision': self.revision, 'execution_owner': self.owner,
                    'latest_observation': self.observation, 'won': self.won, 'done': self.done, 'score': self.score}

    def for_node(self, node, name, args):
        with self.lock:
            if self.fatal is not None:
                raise self.fatal
            model_error = getattr(getattr(self, 'complete', None), 'fatal', None)
            if model_error is not None:
                raise model_error
        if name == 'explore':
            try:
                return self.exploration.for_node(node, name, args)
            except Exception as exc:
                with self.lock:
                    self.fatal = exc
                raise
        with self.lock:
            state = self.public_state()
            if name == 'observe':
                since = self.last_seen.get(node, 0)
                self.last_seen[node] = len(self.records)
                return {**state, 'records_since_last_observe': deepcopy(self.records[since:]), 'executed': False}
            if name != 'act':
                raise ValueError('Unknown environment tool')
            if self.done or self.won:
                return {**state, 'executed': False, 'error': 'episode_finished'}
            if args.get('expected_revision') != self.revision or type(args.get('expected_revision')) is not int:
                return {**state, 'executed': False, 'error': 'stale_revision'}
            if (self.calls >= self.config['max_decisions'] or
                self.calls + self.exploration_calls + self.replay_calls >= self.config['max_environment_calls']):
                return {**state, 'executed': False, 'error': 'environment_budget_exhausted'}
            command = self.command(args.get('command'))
            if command is None:
                return {**state, 'executed': False, 'error': 'one_environment_command_required'}
            self.owner = node
            self.calls += 1
            try:
                obs, reward, done, info = self.env.step([command])
                self.revision += 1
                self.observation, self.won, self.done = obs[0], bool(info['won'][0]), bool(done[0])
                self.score = float(reward[0]) if self.done else 0.0
                record = {'environment': 'real', 'authoritative': True,
                          'node': node, 'command': command, 'state_revision': self.revision,
                          'observation': self.observation, 'reward': reward[0], 'won': self.won, 'done': self.done}
                self.records.append(record)
                write(self.output / 'environment.json', self.records)
            except Exception as exc:
                self.fatal = exc
                raise
            finally:
                self.owner = None
            return {**self.public_state(), 'executed': True, 'command': command}

    def close_node(self, node):
        self.exploration.close_node(node)
        with self.lock:
            if self.owner == node:
                self.owner = None
