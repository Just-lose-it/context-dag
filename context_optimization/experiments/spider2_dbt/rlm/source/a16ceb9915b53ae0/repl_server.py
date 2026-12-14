"""Official LocalREPL inside a network-none container; model RPC uses exec pipes."""
import json
import signal
import sys
import types
from pathlib import Path

# Avoid package __init__ importing host-only model clients. All executed REPL code,
# local namespace, context loading and REPLResult serialization are pinned upstream.
for name, directory in [('rlm','/tmp/rlm_code'),('rlm.core','/tmp/rlm_code/core'),('rlm.environments','/tmp/rlm_code/environments')]:
    package = types.ModuleType(name)
    package.__path__ = [directory]
    sys.modules[name] = package
from rlm.core import comms_utils

wire_in, wire_out = sys.stdin, sys.stdout
def send(value):
    wire_out.write('__RLM_RPC__'+json.dumps(value,ensure_ascii=False)+'\n')
    wire_out.flush()

def bridge(address, request, timeout=300, depth=None):
    remaining = signal.alarm(0)
    try:
        if depth is not None:
            request.depth = depth
        send({'type':'lm_request','request':request.to_dict()})
        response = json.loads(wire_in.readline())
        return comms_utils.LMResponse.from_dict(response)
    finally:
        if remaining:
            signal.alarm(remaining)

def batch_bridge(address, prompts, model=None, timeout=300, depth=0):
    response = bridge(address, comms_utils.LMRequest(prompts=prompts,model=model,depth=depth))
    if not response.success:
        return [comms_utils.LMResponse.error_response(response.error)]*len(prompts)
    return [comms_utils.LMResponse.success_response(c) for c in response.chat_completions]

comms_utils.send_lm_request = bridge
comms_utils.send_lm_request_batched = batch_bridge
from rlm.environments.local_repl import LocalREPL

def timeout_error(*args):
    raise TimeoutError('REPL execution exceeded 90 seconds excluding sub-LLM wait')

signal.signal(signal.SIGALRM, timeout_error)
env = None
for line in wire_in:
    message = json.loads(line)
    if message['op']=='init':
        env = LocalREPL(lm_handler_address=('pipe',1),context_payload=message['context'],depth=message['depth'])
        send({'type':'ready'})
    elif message['op']=='execute':
        signal.alarm(90)
        try:
            result = env.execute_code(message['code']).to_dict()
            # Observability snapshot only; the actual namespace remains complete in the container.
            result['locals'] = {k:str(v)[:20000] for k,v in result['locals'].items() if k not in ('context','context_0')}
            send({'type':'result','result':result})
        finally:
            signal.alarm(0)
    elif message['op']=='close':
        env.cleanup()
        break
