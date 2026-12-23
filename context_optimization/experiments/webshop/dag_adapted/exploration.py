"""Node-local environments rebuilt from a captured real-action prefix.

No state is merged back. Factories must create an independent, reset single-game
environment. Every replay is checked against public real feedback before use.
"""
from copy import deepcopy
from threading import RLock


def initial_text(text):
    return text


class Exploration:
    def __init__(self, world, factory):
        self.world, self.factory = world, factory
        self.branches, self.locks, self.events = {}, {}, []
        self.lock = RLock()
        self.serial = 0

    def log(self, event):
        from adapter import write
        with self.lock:
            self.events.append(deepcopy(event))
            write(self.world.output / 'exploration.json', self.events)

    def state(self, branch):
        return {k: deepcopy(branch[k]) for k in (
            'environment', 'authoritative', 'branch_id', 'base_real_revision',
            'state_revision', 'latest_observation', 'won', 'done')}

    def for_node(self, node, name, args):
        if name != 'explore':
            raise ValueError('Unknown exploration tool')
        command = self.world.command(args.get('command'))
        if command is None:
            return {'environment': 'exploration', 'authoritative': False,
                    'executed': False, 'error': 'one_environment_command_required'}
        if command == 'click[Buy Now]':
            return {'environment': 'exploration', 'authoritative': False,
                    'executed': False, 'error': 'private_purchase_forbidden'}
        with self.lock:
            node_lock = self.locks.setdefault(node, RLock())
        # Different node environments never share this lock.
        with node_lock:
            branch = self.branches.get(node)
            if branch is None:
                created = self.start(node)
                if not created.get('created'):
                    return created
                branch = self.branches[node]
            state = self.state(branch)
            if branch['done'] or branch['won']:
                return {**state, 'executed': False, 'error': 'exploration_finished'}
            if not self.world.reserve_exploration('exploration_calls'):
                return {**state, 'executed': False, 'error': 'environment_budget_exhausted'}
            try:
                obs, reward, done, info = branch['env'].step([command])
            except Exception:
                self.log({**state, 'node': node, 'command': command, 'kind': 'action_error',
                          'action_completed': False})
                branch['env'].close()
                del self.branches[node]
                raise
            branch.update(state_revision=branch['state_revision'] + 1,
                          latest_observation=obs[0], won=bool(info['won'][0]), done=bool(done[0]))
            record = {**self.state(branch), 'node': node, 'command': command,
                      'reward': reward[0], 'executed': True, 'kind': 'action'}
            branch['records'].append(record)
            self.log(record)
            return record

    def start(self, node):
        if self.factory is None:
            return {'environment': 'exploration', 'authoritative': False,
                    'executed': False, 'error': 'exploration_factory_unavailable'}
        with self.world.lock:
            base = self.world.revision
            prefix = deepcopy(self.world.records)
        with self.lock:
            self.serial += 1
            branch_id = f'{node}:explore:{self.serial}'
        env = None
        try:
            env = self.factory()
            obs, _ = env.reset()
            if initial_text(obs[0]) != initial_text(self.world.initial_observation):
                raise ValueError('initial_observation_mismatch')
            current, won, finished = self.world.initial_observation, False, False
            for real in prefix:
                if not self.world.reserve_exploration('replay_calls'):
                    raise ValueError('environment_budget_exhausted')
                replay_obs, reward, done, info = env.step([real['command']])
                current, won, finished = replay_obs[0], bool(info['won'][0]), bool(done[0])
                self.log({'environment': 'exploration', 'authoritative': False,
                          'node': node, 'branch_id': branch_id, 'base_real_revision': base,
                          'kind': 'replay', 'real_revision': real['state_revision'],
                          'command': real['command'], 'observation': current,
                          'reward': reward[0], 'won': won, 'done': finished, 'executed': True})
                if (current, reward[0], won, finished) != (real['observation'], real['reward'], real['won'], real['done']):
                    raise ValueError('replay_feedback_mismatch')
            branch = {'env': env, 'environment': 'exploration', 'authoritative': False,
                      'branch_id': branch_id, 'base_real_revision': base, 'state_revision': 0,
                      'latest_observation': current, 'won': won, 'done': finished, 'records': []}
        except Exception as exc:
            if env is not None:
                env.close()
            failure = {'environment': 'exploration', 'authoritative': False, 'node': node,
                       'branch_id': branch_id, 'base_real_revision': base, 'executed': False,
                       'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__, 'kind': 'start_failed'}
            self.log(failure)
            if not (isinstance(exc, ValueError) and str(exc) in {
                    'initial_observation_mismatch', 'replay_feedback_mismatch', 'environment_budget_exhausted'}):
                with self.world.lock:
                    self.world.fatal = exc
                raise
            return failure
        self.branches[node] = branch
        result = {**self.state(branch), 'node': node, 'executed': False, 'created': True, 'kind': 'start'}
        self.log(result)
        return result

    def close(self):
        for branch in self.branches.values():
            branch['env'].close()
        self.branches.clear()

    def close_node(self, node):
        branch = self.branches.pop(node, None)
        if branch is not None:
            branch['env'].close()


class ProcessEnv:
    """Batch interface over the existing WebShop environment; independent page state."""
    def __init__(self, url, session):
        from context_optimization.datasets.webshop import environment
        environment.WEBSHOP_URL = url
        self.env = environment.webshopEnv()
        if type(session) is not int or session < 0:
            raise ValueError('Expected a nonnegative WebShop instruction ID')
        self.session = f'fixed_{session}'

    def reset(self):
        observation, _, _ = self.env.step(self.session, 'reset')
        return [observation], {'won': [False]}

    def step(self, actions):
        if len(actions) != 1:
            raise ValueError('Expected one WebShop action')
        previous = deepcopy(self.env.sessions)
        try:
            observation, reward, done = self.env.step(self.session, actions[0])
        except AssertionError:
            self.env.sessions = previous
            observation, reward, done = 'Invalid action!', 0.0, False
        return [observation], [reward], [done], {'won': [done and reward == 1.0]}

    def close(self):
        self.env.sessions.clear()


def webshop_factory(url, session):
    """Copies use the same instruction ID with independent navigation state."""
    def create():
        return ProcessEnv(url, session)
    return create
