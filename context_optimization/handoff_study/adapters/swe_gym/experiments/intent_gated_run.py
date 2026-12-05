"""Observe and execute in one conversation; stop on an explicit no-delegation declaration.

This diagnostic checks declared intent, not semantic compliance with a chosen scope.
It never replays declarations from a previous experiment.
"""
from . import scratch_run
from .intent_probe import EXECUTION_DIAGNOSTIC, declares_no_delegation


def configure(native):
    base_inputs, base_extend = native.load_inputs, native.extend_original
    def inputs(release, case):
        config, bundle, summary = base_inputs(release, case)
        config.update(max_turns=64, max_environment_calls=80, max_workers=4, per_node_turn_limit=32,
                      scope='Observe and execute in one conversation; stop on explicit no-delegation intent; no historical plan replay.')
        return config,bundle,summary
    def extend(tools, execute):
        module, prompt, source = base_extend(tools, execute)
        module.WORKER_PROMPT += '\n\n' + EXECUTION_DIAGNOSTIC
        return module,prompt,source
    native.load_inputs, native.extend_original, native.NODE_TURN_LIMIT = inputs,extend,32
    base_run = native.run
    def run(bundle, summary, complete, execute, **limits):
        def guarded(messages, tools):
            reply = complete(messages,tools)
            if tools and declares_no_delegation(reply):
                raise RuntimeError('Stopped: model declared no delegation; pending tools not executed')
            return reply
        return base_run(bundle,summary,guarded,execute,**limits)
    native.run = run
    return native


def main():
    native = configure(scratch_run.isolated_module('native_run.py', '_intent_gated_native'))
    native.main()


if __name__ == '__main__':
    main()
