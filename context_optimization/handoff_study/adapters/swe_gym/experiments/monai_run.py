"""Same native milestone DAG settings, authorized MONAI case only."""
from . import scratch_run

CASE = '07_Project-MONAI__MONAI-5686'


def build_native():
    fresh = scratch_run.isolated_module('scratch_run.py', '_monai_fresh')
    fresh.CASE = CASE
    native = scratch_run.isolated_module('native_run.py', '_monai_native')
    native.scratch_run = fresh
    def inputs(release, case):
        config, bundle, summary = fresh.fresh_inputs(release, case)
        config.update(max_turns=64, max_environment_calls=80, max_workers=4,
                      per_node_turn_limit=32,
                      scope='One from-scratch MONAI task, no prior summary, history or result supplied.',
                      budget_policy='32 turns per node; 64 model requests and 80 environment operations globally.')
        return config, bundle, summary
    native.load_inputs = inputs
    native.NODE_TURN_LIMIT = 32
    return native


def main():
    build_native().main()


if __name__ == '__main__':
    main()
