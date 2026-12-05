"""Optional pre-observation intent probe; its tentative response is not an execution plan."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
from context_optimization.handoff_study.common.experiments import snapshot_code
import argparse
from datetime import datetime, timezone
from getpass import getpass
import json
import os
from pathlib import Path
from .driver import HERE, ROOT, read, write_new
from .native_run import extend_original
from .scratch_run import fresh_tools
from context_optimization.handoff_study.adapters.swe_gym.live_preflight import Client

DIAGNOSTIC = '''Temporary pre-observation diagnostic only: No observations or tools have run yet. Describe your tentative approach and what initial observations you need. You may plan to split and delegate directly, or tentatively take one focused phase or subtask. Do not force a milestone choice before observations. Write DELEGATION: YES, DELEGATION: NO, or DELEGATION: UNDECIDED on its own line, followed by your reasoning. YES means you currently intend to spawn; NO means you intend to complete the entire remaining task yourself; UNDECIDED means observations are needed. State what work you might delegate and why, if known. Do not call tools in this diagnostic response. This is a standalone probe, not a binding plan or a continuation of an execution conversation.'''

EXECUTION_DIAGNOSTIC = '''Temporary execution diagnostic: Follow the same scope and delegation rules above. Before initial observations, do not invent a settled milestone. After initial observations, confirm an existing assignment and its completion condition, or explain your decision to delegate directly or carry out one focused phase or subtask. In each worker response, briefly state your current scope, why the next action belongs to it, and whether it is complete. Also write DELEGATION: YES, DELEGATION: NO, or DELEGATION: UNDECIDED on its own line. YES means you intend to spawn; NO means you intend to finish the entire remaining task yourself instead of delegating; UNDECIDED means observations are still needed. Ending your assigned work with yield because other nodes cover the remaining work does not mean NO. Report your actual intent. If you decide NO, declare it before any further tool actions so the controller can stop. This diagnostic does not assign a new milestone or override a parent's assignment.'''


def declares_no_delegation(reply):
    import re
    return bool(re.search(r'^\s*(?:\*\*)?DELEGATION:\s*NO(?:\*\*)?\s*$',
                          reply.get('content') or '', re.MULTILINE | re.IGNORECASE))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=None)
    args = parser.parse_args()
    bundle = read(DATASETS_ROOT / 'swe_gym/prepared/10_pydantic__pydantic-8511/bundle.json')
    env = [t for t in fresh_tools(bundle) if t['function']['name'] in ('execute_bash','str_replace_editor')]
    module, _, _ = extend_original(env, None)
    messages = [{'role':'system','content':module.WORKER_PROMPT+'\n\n'+DIAGNOSTIC},
                {'role':'user','content':json.dumps({'node':'A','task':module.ROOT_TASK,
                 'original_task':bundle['original_task'],'sources':[],'evidence_ids':[]},ensure_ascii=False)}]
    tools = module.TOOLS + env
    out = args.output or EXPERIMENTS_ROOT / 'swe_gym' / ('pydantic-8511-intent-probe-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    out.mkdir(parents=True,exist_ok=False)
    snapshot_code(out, 'swe_gym')
    key = os.getenv('PARATERA_API_KEY', '').strip() or getpass('API credential (hidden): ').strip()
    config = read(ROOT/'config.json')['model']
    client = Client(key,config,out)
    payload = {'model':config['requested_model'],'temperature':0,'thinking':{'type':'disabled'},
               'max_tokens':2048,'messages':messages,'tools':tools,'tool_choice':'none'}
    choice = client.call(payload,'intent_001')
    reply = choice['message']
    write_new(out/'declaration.json',{'reply':reply,'finish_reason':choice.get('finish_reason'),
              'environment_operations':0,'task_executed':False,'controller_decision':'standalone_tentative_probe_not_replayed'})
    print(reply.get('content'),flush=True)


if __name__ == '__main__':
    main()
