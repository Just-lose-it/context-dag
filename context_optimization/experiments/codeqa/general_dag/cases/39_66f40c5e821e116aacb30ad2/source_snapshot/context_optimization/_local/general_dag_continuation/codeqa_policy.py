"""Local CodeQA policy: unlimited environment calls, 30 worker / 32 finalizer turns."""
from copy import deepcopy
from context_optimization._local.general_dag_continuation.general_dag import runtime as dag
from run_codeqa_retry import experiment
ordinary, DATA, read, BudgetEnd = experiment.ordinary, experiment.DATA, experiment.read, experiment.BudgetEnd

def policy(arm, task, complete, execute, config):
    counts = {'model_calls': 0, 'environment_calls': 0, 'summary_calls': 0, 'finalizer_calls': 0}
    requests, trace = [], []
    def model(messages, tools):
        if counts['model_calls'] >= config['max_model_calls']:
            raise BudgetEnd('model_budget_exhausted')
        counts['model_calls'] += 1
        counts['summary_calls'] += int(messages[0]['content'] == dag.SUMMARY_PROMPT)
        counts['finalizer_calls'] += int(arm == 'general_dag' and messages[0]['content'] == dag.FINALIZER_PROMPT)
        reply = complete(deepcopy(messages), deepcopy(tools))
        requests.append({'messages': deepcopy(messages), 'tools': deepcopy(tools), 'reply': deepcopy(reply)})
        return reply
    def environment(name, args):
        counts['environment_calls'] += 1
        return execute(name, args)
    answer, status, error = None, 'concluded', None
    tools = read(DATA / 'tools.json')
    try:
        if arm == 'general_dag':
            module = dag.build(tools, environment)
            assert module.WORKER_PROMPT == dag.WORKER_PROMPT
            assert module.FINALIZER_PROMPT == dag.FINALIZER_PROMPT
            answer = module.run(task, model, trace=trace, max_nodes=config['max_nodes'],
                                max_turns=config['finalizer_turn_limit'], max_workers=1,
                                worker_turn_limit=config['per_node_turn_limit'],
                                max_model_calls=config['max_model_calls'])
        elif arm == 'loop':
            result = ordinary.run(task, model, environment, tools, max_turns=config['max_model_calls'])
            answer, trace = result['answer'], result['trace']
            status = result.get('status', status)
        else:
            raise ValueError('Unknown arm')
    except BudgetEnd as exc:
        status = str(exc)
    except Exception as exc:
        status, error = 'runtime_error', type(exc).__name__ + ': ' + str(exc)
    return {'status': status, 'error': error, 'answer': answer, **counts, 'trace': trace, 'requests': requests,
            'spawn_calls': sum(e.get('event') == 'spawn' for e in trace),
            'nodes': [e['node'] for e in trace if e.get('event') == 'handoff']}
