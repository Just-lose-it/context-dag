"""Native RLM/Compiler action decisions over the frozen DAG environment contract."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import time
import importlib.metadata
from threading import BoundedSemaphore
from common import SharedClient, examples, write, response_usage
from .world import World

RESOURCE_LIMIT = json.loads((Path(__file__).parent / 'reference/dag_config.json').read_text(encoding='utf-8'))['max_workers']


def record_environment(output, env_config):
    versions = {}
    for name in ('requests', 'beautifulsoup4', 'jsonschema'):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    write(Path(output) / 'environment_versions.json', versions)
    write(Path(output) / 'environment_config.json', env_config)


def verify_selected_initial(selection_file, case, initial):
    """Compare against the existing DAG case record when one accompanies a manifest."""
    if selection_file is None:
        return {'verified': False, 'reason': 'no_selection_file'}
    reference = Path(selection_file).parent / f'case_{case:02d}' / 'initial_observation.json'
    if not reference.is_file():
        return {'verified': False, 'reason': 'reference_not_recorded'}
    expected = json.loads(reference.read_text(encoding='utf-8'))['observation']
    if expected != initial:
        raise ValueError('Initial observation differs from frozen selected case')
    return {'verified': True, 'reference': str(reference)}


class BranchClient(SharedClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.request_slots = BoundedSemaphore(RESOURCE_LIMIT)

    def request(self, *args, **kwargs):
        with self.request_slots:
            return super().request(*args, **kwargs)

    def check(self):
        if self.fatal is not None:
            raise self.fatal

    def usage(self):
        usage = super().usage()
        usage['cached_prompt_tokens'] = sum(
            (response_usage(r['response']).get('prompt_tokens_details') or {}).get('cached_tokens', 0) or 0
            for r in self.records)
        usage['requests_without_reported_usage'] = self.count - sum(
            bool(response_usage(r['response'])) for r in self.records)
        return usage


class HelperScope:
    """One native completion/tool lifetime, with explicitly named private branches."""
    def __init__(self, world, name, allow_actions=False):
        self.world, self.name, self.nodes = world, name, set()
        self.allow_actions = allow_actions

    def call(self, name, args):
        self.world.complete.check()
        if name == 'observe':
            return self.world.for_node(self.name, 'observe', {})
        if name == 'act' and self.allow_actions:
            result = self.world.for_node(self.name, 'act', {'command': args.get('command'),
                                                        'expected_revision': self.world.revision})
            self.world.decision_feedback.append({'selection': {'method': 'rlm', 'submitted': args.get('command')},
                                                 'feedback': result})
            write(Path(self.world.output) / 'trace.json', self.world.decision_feedback)
            return result
        if name == 'explore':
            branch = args.get('branch', 'default')
            if not isinstance(branch, str) or not branch:
                raise ValueError('branch must be a nonempty string')
            node = self.name + ':' + branch
            with self.world.lock:
                active = getattr(self.world, 'active_private_nodes', None)
                if active is None:
                    active = self.world.active_private_nodes = set()
                if node not in active and len(active) >= RESOURCE_LIMIT:
                    return {'environment': 'exploration', 'authoritative': False, 'executed': False,
                            'error': 'exploration_capacity_exhausted'}
                active.add(node)
                self.nodes.add(node)
            try:
                return self.world.for_node(node, 'explore', {'command': args.get('command')})
            finally:
                with self.world.lock:
                    if node not in self.world.exploration.branches:
                        active.discard(node)
        if name == 'explore_batched':
            trials = args.get('trials')
            if not isinstance(trials, list) or not trials:
                raise ValueError('trials must be a nonempty list')
            branches = [trial['branch'] for trial in trials]
            if any(not isinstance(b, str) or not b for b in branches) or len(set(branches)) != len(branches):
                raise ValueError('Each parallel trial requires a distinct nonempty branch')
            if any(not isinstance(t.get('commands'), list) or not t['commands'] for t in trials):
                raise ValueError('Each trial requires a nonempty commands list')

            def trial_steps(trial):
                results = []
                for command in trial['commands']:
                    result = self.call('explore', {'branch': trial['branch'], 'command': command})
                    results.append(result)
                    if not result.get('executed') or result.get('done') or result.get('won'):
                        break
                return {'branch': trial['branch'], 'results': results}

            with ThreadPoolExecutor(max_workers=RESOURCE_LIMIT) as pool:
                return list(pool.map(trial_steps, trials))
        raise ValueError('Only observe/explore/explore_batched are available in analysis')

    def close(self):
        errors = []
        for node in sorted(self.nodes):
            try:
                self.world.close_node(node)
            except Exception as exc:
                errors.append(exc)
            finally:
                with self.world.lock:
                    getattr(self.world, 'active_private_nodes', set()).discard(node)
        if errors:
            raise errors[0]


def decision_context(world):
    # Only public real feedback and actual recorded private feedback enter context.
    return json.dumps({'initial_observation': world.initial_observation,
                       'real_state': world.public_state(), 'real_actions': world.records,
                       'submitted_action_feedback': getattr(world, 'decision_feedback', []),
                       'private_investigations': world.exploration.events,
                       'private_warning': 'authoritative=false observations never transfer selected options or complete the real purchase'},
                      ensure_ascii=False)


def run_native_episode(env, strategy, client, method, task_type, initial, config, output,
                       exploration_factory=None):
    world = World(env, initial, task_type, config, output, exploration_factory)
    world.complete = client
    client.world = world
    strategy.world = world
    trace, started = [], time.perf_counter()
    world.decision_feedback = trace
    result = {'method': method, 'success': False, 'status': 'unfinished',
              'example_keys': [key for key, _ in examples(task_type, config)]}
    try:
        for index in range(config['max_model_calls']):
            client.check()
            if (world.calls >= config['max_decisions'] or
                    world.calls + world.exploration_calls + world.replay_calls >= config['max_environment_calls']):
                result['status'] = 'environment_budget_exhausted'
                break
            selected, detail = strategy.decide(decision_context(world), task_type, index)
            client.check()
            if method == 'rlm':
                result['status'] = ('success' if world.won else 'environment_terminated' if world.done
                    else 'environment_budget_exhausted'
                    if world.calls >= config['max_decisions'] or world.calls + world.exploration_calls + world.replay_calls >= config['max_environment_calls']
                    else 'unfinished')
                break
            feedback = world.for_node(method, 'act', {'command': selected['action'],
                                                       'expected_revision': world.revision})
            trace.append({'selection': detail, 'feedback': feedback})
            write(Path(output) / 'trace.json', trace)
            if world.won or world.done:
                result['status'] = 'success' if world.won else 'environment_terminated'
                break
            if feedback.get('error') == 'environment_budget_exhausted':
                result['status'] = 'environment_budget_exhausted'
                break
        else:
            result['status'] = 'decision_budget_exhausted'
    except Exception as exc:
        result.update(status='success' if world.won else 'failed', error_type=type(exc).__name__)
    finally:
        try:
            world.exploration.close()
        except Exception as exc:
            result['cleanup_error_type'] = type(exc).__name__
    result.update(success=world.won, score=world.score, real_environment_calls=world.calls,
                  exploration_environment_calls=world.exploration_calls, replay_environment_calls=world.replay_calls,
                  environment_calls=world.calls + world.exploration_calls + world.replay_calls,
                  model_calls=client.count, analysis_calls=client.analysis_calls,
                  usage=client.usage(), elapsed_seconds=time.perf_counter() - started)
    write(Path(output) / 'result.json', result)
    return result
