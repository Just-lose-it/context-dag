"""Current subgoal-memory experiment configuration, without legacy diagnostic prompts."""
from pathlib import Path
from context_optimization.general_dag import runtime as subgoal_runtime
from context_optimization.handoff_study.common.prompts import apply_dataset_prompts


def configure(native):
    base_inputs = native.load_inputs
    def inputs(release, case):
        config, bundle, summary = base_inputs(release, case)
        config.update(max_turns=64, max_environment_calls=80, max_workers=1,
                      per_node_turn_limit=32, scope='One subgoal per node; archived summaries and trajectory retrieval.',
                      summary_policy='Runtime-generated summary at node end; summary calls count toward the global model budget.')
        return config, bundle, summary
    def extend(tools, execute):
        return (apply_dataset_prompts(subgoal_runtime.build(tools, execute), 'swe_gym'), subgoal_runtime.ORIGINAL_PROMPT,
                Path(subgoal_runtime.__file__).read_text(encoding='utf-8'))
    native.load_inputs = inputs
    native.extend_original = extend
    native.NODE_TURN_LIMIT = 32
    return native


def main():
    from . import scratch_run
    configure(scratch_run.isolated_module('native_run.py', '_subgoal_native')).main()


if __name__ == '__main__':
    main()
