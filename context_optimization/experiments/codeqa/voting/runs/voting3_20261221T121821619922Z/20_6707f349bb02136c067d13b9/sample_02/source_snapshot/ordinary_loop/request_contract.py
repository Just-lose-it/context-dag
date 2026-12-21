from copy import deepcopy
from context_optimization.general_dag_mend.request_contract import work_schema


def guarded_complete(model):
    def complete(messages, tools):
        # Never execute incomplete structured output. Recovery consumes the same global budget.
        history = deepcopy(messages)
        while True:
            reply = model(history, tools)
            if reply.pop('_truncated', False) or reply.pop('_invalid', False):
                history.append({'role': 'user', 'content': 'The previous response was incomplete or invalid; no actions were executed. Return a complete response using the required format.'})
                continue
            return reply
    return complete
