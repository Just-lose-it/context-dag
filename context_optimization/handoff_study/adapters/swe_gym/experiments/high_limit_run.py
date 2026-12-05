"""Same native DAG prompt with user-authorized higher execution limits."""
from . import scratch_run, driver


def main():
    native = scratch_run.isolated_module('native_run.py', '_high_limit_native')
    base_inputs = native.load_inputs
    def inputs(release, case):
        config, bundle, summary = base_inputs(release, case)
        config.update(max_turns=64, max_environment_calls=80, max_workers=4,
                      per_node_turn_limit=32,
                      budget_policy='User-requested higher limits: 32 turns per node, 64 requests and 80 environment operations globally.')
        return config, bundle, summary
    native.load_inputs = inputs
    native.NODE_TURN_LIMIT = 32
    native.main()


if __name__ == '__main__':
    main()
