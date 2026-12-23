"""Pinned native RLM completion loop; only host context/client/REPL bridges differ."""
from contextlib import contextmanager
from pathlib import Path
import json
from common import write
from native import load_rlm
from method_prompts import rlm_prompt
from repl_bridge import ReplWorker


class RLMStrategy:
    def __init__(self, client, config, output, worker_factory=ReplWorker):
        self.client, self.config, self.output = client, config, Path(output)
        self.worker_factory = worker_factory
        self.world = None

    def decide(self, history, task_type, index):
        load_rlm()
        from rlm.core.rlm import RLM
        from rlm.core.types import REPLResult, UsageSummary, ModelUsageSummary
        from rlm.logger import RLMLogger
        prompt, records = rlm_prompt(task_type, self.config)
        out = self.output / 'rlm' / f'decision_{index:03d}'
        write(out / 'examples.json', records)
        (out / 'system.txt').write_text(prompt, encoding='utf-8')
        client, config = self.client, self.config
        factory, episode_output = self.worker_factory, self.output
        world = self.world
        root_rounds = 0

        class Handler:
            def completion(self, messages, model=None):
                nonlocal root_rounds
                root_rounds += 1
                client.budget_details = {'root_rounds_remaining': max(0, config['rlm']['max_iterations'] - root_rounds)}
                return client.request(messages, role='rlm_root')

            def get_usage_summary(self):
                usage = client.usage()
                return UsageSummary({config['model']: ModelUsageSummary(client.count,
                    usage['prompt_tokens'], usage['completion_tokens'])})

        class HistoryEnvironment:
            def __init__(self):
                from branch_support.session import HelperScope
                self.scope = HelperScope(world, f'rlm:{index}', allow_actions=True) if world is not None else None
                kwargs = {'environment_helper': self.scope.call} if self.scope else {}
                self.worker = factory(history, client, config, episode_output, allow_submodels=True, allow_actions=True, **kwargs)

            def execute_code(self, code):
                frame = self.worker.execute(code)
                return REPLResult(stdout=frame['stdout'], stderr=frame['stderr'],
                    locals={k: '' for k in frame['variables']}, execution_time=frame['execution_time'])

            def cleanup(self):
                errors = []
                try:
                    self.worker.close()
                except Exception as exc:
                    errors.append(exc)
                if self.scope:
                    try:
                        self.scope.close()
                    except Exception as exc:
                        errors.append(exc)
                if errors:
                    client.fatal = client.fatal or errors[0]
                    raise client.fatal

        class NativeRoot(RLM):
            @contextmanager
            def _spawn_completion_context(self, context):
                environment = HistoryEnvironment()
                try:
                    yield Handler(), environment
                finally:
                    environment.cleanup()

        root = NativeRoot(backend='openai', backend_kwargs={'model_name': config['model']},
            max_depth=config['rlm']['max_depth'], max_iterations=config['rlm']['max_iterations'],
            custom_system_prompt=prompt, logger=RLMLogger(log_dir=str(out), file_name='native'), verbose=False)
        # No physical simulator object is exposed to native code or submodels.
        result = root.completion(history, root_prompt=json.loads(history)['initial_observation']
            + '\n\nComplete the shopping task using the REPL context, observe, explore, and act.')
        client.check()
        return {'action': result.response, 'thought_suffix': ''}, {'method': 'rlm', 'answer': result.response}
