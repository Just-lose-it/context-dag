"""Scripted responders and Docker doubles only: never construct an API client."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from context_optimization.handoff_study.adapters.swe_gym.experiments import driver, runtime, scoring


def tool(name, **args):
    return {'tool_calls': [{'id': name, 'type': 'function',
                           'function': {'name': name, 'arguments': json.dumps(args)}}]}


def child(i, sources):
    return {'id': i, 'prompt': 'Investigate ' + i, 'sources': sources}


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        # Any accidental network attempt makes these tests fail immediately.
        self.net = patch('socket.socket', side_effect=AssertionError('Network forbidden offline'))
        self.net.start()
        self.addCleanup(self.net.stop)
        self.release = self.base / 'release'
        driver.prepare(self.release)
        self.config, self.bundle, self.summary = driver.load_case(self.release, driver.CASES[0])

    def run_script(self, replies, **limits):
        queue = iter(replies)
        executed = []
        def complete(messages, tools):
            return next(queue)
        def execute(name, args):
            executed.append((name, args))
            return {'stdout': 'live observation', 'exit_code': 0}
        result = runtime.run(self.bundle, self.summary, complete, execute,
                             environment_verified=True, **limits)
        return result, executed

    def test_all_five_frozen_requests_match_runtime_and_original_settings(self):
        for case in driver.CASES:
            config, bundle, summary = driver.load_case(self.release, case)
            payload = driver.read(self.release / case / 'first_request.offline.json')
            source = driver.read(driver.REPO_ROOT / config['inputs']['original_config']['path'])
            for key in ('image_id', 'base_commit', 'max_turns', 'max_environment_calls',
                        'max_history_calls', 'max_output_tokens', 'temperature', 'thinking'):
                self.assertEqual(config[key], source[key])
            self.assertEqual(payload['tools'], runtime.toolset(bundle))
            self.assertEqual(payload['messages'], runtime.initial_messages(bundle, summary,
                             runtime.Node('A', 'Continue and complete the original coding task from this handoff.')))
            self.assertEqual(summary['cut'], bundle['cut'])
            self.assertNotIn('evaluator', json.dumps(payload))
            self.assertNotIn('reference_and_tests', json.dumps(payload))
        self.assertNotIn('11_python__mypy-10308', driver.CASES)

    def test_release_and_output_refuse_overwrite(self):
        with self.assertRaises(FileExistsError):
            driver.prepare(self.release)
        with patch.object(driver, 'default_docker', side_effect=AssertionError('No Docker')):
            with self.assertRaises(FileExistsError):
                driver.run_case(self.release, driver.CASES[0], self.release)

    def test_tampered_request_rejected(self):
        p = self.release / driver.CASES[0] / 'first_request.offline.json'
        p.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'artifact changed'):
            driver.load_case(self.release, driver.CASES[0])

    def test_readiness_gate(self):
        with self.assertRaisesRegex(RuntimeError, 'checkpoint'):
            runtime.run(self.bundle, self.summary, None, None)

    def test_handoff_identity_rejected(self):
        summary = deepcopy(self.summary)
        summary['cut'] += 1
        with self.assertRaisesRegex(ValueError, 'cut'):
            runtime.run(self.bundle, summary, None, None, environment_verified=True)

    def test_diamond_waits_for_sibling_and_uses_explicit_sources(self):
        replies = [tool('spawn', result='initial', nodes=[child('B', ['A']), child('C', ['A'])]),
                   tool('spawn', result='B finding', nodes=[child('D', ['A', 'B', 'C'])]),
                   tool('yield', result='C finding'), tool('read_dag', verbose=True), tool('finish')]
        result, _ = self.run_script(replies)
        d = next(e for e in result['trace'] if e['event'] == 'handoff' and e['node'] == 'D')
        self.assertEqual(d['source_results'], {'A': 'initial', 'B': 'B finding', 'C': 'C finding'})
        messages = result['node_messages']['D']
        self.assertEqual(json.loads(messages[2]['tool_calls'][0]['function']['arguments']), {'verbose': True})
        self.assertEqual(json.loads(messages[3]['content'])['source_results'], d['source_results'])
        self.assertEqual(result['status'], 'model_finished_not_test_scored')
        self.assertEqual(result['model_calls'], 5)
        self.assertEqual(len(result['node_messages']['A']), 3)

    def test_live_tools_and_history_retained_within_node(self):
        r, executed = self.run_script([tool('read_history', subgoal_ids=['S01']),
                                      tool('execute_bash', command='echo test'),
                                      tool('str_replace_editor', command='view', path='/testbed'), tool('finish')])
        self.assertEqual(r['history_calls'], 1)
        self.assertEqual(r['environment_calls'], 2)
        self.assertEqual(len(executed), 2)
        last_call = [e for e in r['trace'] if e['event'] == 'model_call'][-1]
        self.assertEqual(len([m for m in last_call['messages'] if m['role'] == 'tool']), 3)

    def test_invalid_history_cannot_read_other_task_or_future(self):
        r, _ = self.run_script([tool('read_history', subgoal_ids=['S999']), tool('finish')])
        observation = next(e['observation'] for e in r['trace'] if e['event'] == 'observation')
        self.assertIn('error', observation)
        self.assertEqual(r['history_calls'], 1)

    def test_model_budget_global_including_finalizer(self):
        r, _ = self.run_script([tool('yield', result='not fixed')], max_turns=1)
        self.assertEqual(r['model_calls'], 1)
        self.assertEqual(r['status'], 'turn_budget_exhausted')

    def test_environment_budget_global_across_spawn(self):
        r, executed = self.run_script([tool('execute_bash', command='first'),
                                      tool('spawn', nodes=[child('B', ['A'])]),
                                      tool('execute_bash', command='second')], max_environment_calls=1)
        self.assertEqual(len(executed), 1)
        self.assertEqual(r['status'], 'environment_budget_exhausted')

    def test_history_budget_global_across_spawn(self):
        r, _ = self.run_script([tool('read_history', subgoal_ids=[]),
                               tool('spawn', nodes=[child('B', ['A'])]),
                               tool('read_history', subgoal_ids=[])], max_history_calls=1)
        self.assertEqual(r['history_calls'], 1)
        self.assertEqual(r['status'], 'history_budget_exhausted')

    def test_no_partial_spawn_for_invalid_or_future_sources(self):
        r, _ = self.run_script([tool('spawn', nodes=[child('B', []), child('C', ['B'])]), tool('finish')])
        self.assertEqual(len(r['nodes']), 1)
        self.assertEqual(r['spawn_calls'], 0)

    def test_node_limit_and_consolidation_share_budget(self):
        r, _ = self.run_script([tool('yield', result='partial')], max_nodes=1)
        self.assertEqual(r['status'], 'node_budget_exhausted')
        r, _ = self.run_script([tool('yield', result='partial'), tool('execute_bash', command='check'), tool('finish')])
        self.assertEqual(r['environment_calls'], 1)
        self.assertEqual(r['model_calls'], 3)

    def test_local_answer_cannot_end_siblings(self):
        r, _ = self.run_script([tool('spawn', nodes=[child('B', []), child('C', [])]),
                               {'content': 'B local finding'}, tool('yield', result='C local finding'), tool('finish')])
        self.assertEqual(r['model_calls'], 4)
        self.assertIn('C', r['results'])

    def test_terminal_batch_rejected_before_live_side_effects(self):
        combined = {'tool_calls': tool('execute_bash', command='edit')['tool_calls'] + tool('finish')['tool_calls']}
        with self.assertRaisesRegex(ValueError, 'alone'):
            self.run_script([combined])

    def test_scoring_routes_existing_suite_and_exact_pydantic_repro(self):
        class Docker:
            def __init__(self, text):
                self.text, self.commands = text, []
            def start(self):
                return 'independent'
            def exec(self, name, args, **kwargs):
                self.commands.append(args)
                return SimpleNamespace(returncode=0, stdout=self.text, stderr='')
        for case in driver.CASES:
            d = Docker('x(y=3) a(b=1)\n')
            base = {'status': 'scored', 'all_official_passed': True, 'task_completed': True}
            with patch.object(scoring, 'priority_score', return_value=base) as delegated:
                result = scoring.score(d, 'base-relative-patch', self.base, 'candidate',
                                       {'case': case, 'base_commit': 'base'})
            delegated.assert_called_once()
            if case.startswith('10_'):
                self.assertTrue(result['original_reproduction_passed'])
                self.assertEqual(d.commands[0], ['git', 'reset', '--hard', 'base'])
        d = Docker('wrong output')
        with patch.object(scoring, 'priority_score', return_value={'status': 'scored', 'all_official_passed': True}):
            self.assertFalse(scoring.score(d, '', self.base, 'bad', {'case': driver.CASES[2]})['task_completed'])

    def test_full_driver_with_stub_preserves_conan_checkpoint_and_tools(self):
        case = driver.CASES[-1]
        config, _, _ = driver.load_case(self.release, case)
        expected = (driver.REPO_ROOT / config['inputs']['checkpoint']['path']).read_text(encoding='utf-8')
        commands = []
        class Docker:
            cleaned = False
            def __init__(self, out):
                pass
            def start(self):
                return 'agent'
            def exec(self, name, args, **kwargs):
                commands.append(args)
                text = ''
                if args[:2] == ['git', 'rev-parse']:
                    text = config['base_commit'] + '\n'
                elif args[:3] == ['git', 'diff', '--binary']:
                    text = expected
                elif args[:2] == ['git', 'diff']:
                    text = expected + '\nnew-fix'
                elif args[0] == 'python':
                    text = json.dumps({'observation': 'editor result'})
                return SimpleNamespace(returncode=0, stdout=text, stderr='')
            def cleanup(self):
                self.cleaned = True
        d = Docker(None)
        baseline = {'status': 'scored', 'failures': config['expected_failures'], 'target_passed': False,
                    'regression_passed': True, 'original_reproduction_passed': None}
        replies = iter([tool('execute_bash', command='echo offline'),
                        tool('str_replace_editor', command='view', path='/testbed'), tool('finish')])
        with patch.object(driver, 'score', side_effect=[baseline, {'task_completed': True}]) as evaluator:
            metrics = driver.run_case(self.release, case, self.base / 'run',
                                      complete=lambda m, t: next(replies), docker_factory=lambda out: d)
        self.assertEqual(metrics['environment_calls'], 2)
        self.assertEqual(metrics['model_calls'], 3)
        self.assertFalse(metrics['usage_complete'])
        self.assertEqual(evaluator.call_args.args[1], expected + '\nnew-fix')
        self.assertIn(['git', 'diff', config['base_commit'], '--binary', '--', *config['product_paths']], commands)
        self.assertTrue(d.cleaned)

    def test_failed_baseline_prevents_callback_and_cleans_up(self):
        d = SimpleNamespace(image_id=None, start=lambda: 'agent', cleanup=lambda: None)
        callback = unittest.mock.Mock(side_effect=AssertionError('Model must not run'))
        with patch.object(driver, 'verify_agent', return_value=''), patch.object(driver, 'score', return_value={
                'status': 'scored', 'failures': 0, 'target_passed': True, 'regression_passed': True}):
            with self.assertRaisesRegex(RuntimeError, 'Baseline'):
                driver.run_case(self.release, driver.CASES[0], self.base / 'bad-run',
                                complete=callback, docker_factory=lambda out: d)
        callback.assert_not_called()

    def test_all_five_driver_to_real_evaluator_with_simulated_container(self):
        # Exercise actual pytest selection, XML parsing, reproduction criteria,
        # product patch routing and candidate scoring for every frozen case.
        # The container is simulated; this is explicitly not a repair result.
        for case in driver.CASES:
            config, _, _ = driver.load_case(self.release, case)
            expected = (driver.REPO_ROOT / config['inputs']['checkpoint']['path']).read_text(encoding='utf-8')
            evaluator = driver.read((driver.REPO_ROOT / 'context_optimization') / 'datasets/swe_gym/selection/cases' / case / 'evaluator_only/reference_and_tests.json')
            expansion_path = driver.DATASETS_ROOT / 'swe_gym/environment_readiness' / case / 'test_id_expansions.json'
            expansions = driver.read(expansion_path) if expansion_path.exists() else {}
            targets = {t.split('::')[-1] for raw in evaluator['FAIL_TO_PASS'] for t in expansions.get(raw, [raw])}
            class Docker:
                def __init__(self):
                    self.containers = {}
                def start(self):
                    name = str(len(self.containers))
                    self.containers[name] = {'candidate': False, 'xml': ''}
                    return name
                def exec(self, name, args, **kwargs):
                    state = self.containers[name]
                    text, code = '', 0
                    if args[:2] == ['git', 'rev-parse']:
                        text = config['base_commit']
                    elif args[:3] == ['git', 'diff', '--binary']:
                        text = expected
                    elif args[:2] == ['git', 'diff']:
                        text = 'simulated base-relative product diff'
                    elif args[:2] == ['git', 'apply'] and kwargs.get('input') == 'simulated base-relative product diff':
                        state['candidate'] = True
                    elif 'pytest' in args:
                        ids = args[args.index('--junitxml=/tmp/evaluation.xml') + 1:]
                        body = []
                        for identifier in ids:
                            testname = identifier.split('::')[-1]
                            fail = testname in targets and not state['candidate']
                            body.append('<testcase name="' + testname + '">' + ('<failure/>' if fail else '') + '</testcase>')
                            code |= int(fail)
                        state['xml'] = '<testsuites><testsuite>' + ''.join(body) + '</testsuite></testsuites>'
                    elif args[0] == 'cat':
                        text = state['xml']
                    elif 'reproduce_error.py' in args or 'test_lstsq_issue.py' in args:
                        text = ('x(y=3) a(b=1)' if case.startswith('10_') else
                                'Residuals shape is correct.' if case.startswith('06_') else 'loss.requires_grad: True') if state['candidate'] else 'not fixed'
                    return SimpleNamespace(returncode=code, stdout=text, stderr='')
                def cleanup(self):
                    pass
            metrics = driver.run_case(self.release, case, self.base / ('integration-' + case),
                                      complete=lambda m, t: tool('finish'), docker_factory=lambda out: Docker())
            self.assertTrue(metrics['score']['task_completed'], case)
            self.assertEqual(metrics['score']['tests'], driver.read(driver.DATASETS_ROOT / 'swe_gym/environment_readiness' / case / 'readiness.json')['tests'])


if __name__ == '__main__':
    unittest.main()
