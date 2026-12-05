"""Build provider-ready messages after a single summary has been frozen."""
import argparse
import json
from pathlib import Path
from .runtime import METHODS, history_schema, initial_messages, environment_tools

def build_requests(bundle,summary,model_config,max_tokens=2048):
    # Never pass the bundle itself to the agent. It contains privileged history.
    tools=environment_tools(bundle['environment_tools'])
    return {method:{'model':model_config['requested_model'],'temperature':model_config['temperature'],
                    'thinking':model_config['thinking'],'max_tokens':max_tokens,
                    'messages':initial_messages(bundle,method,summary),
                    'tools':tools+history_schema(method),'tool_choice':'auto'} for method in METHODS}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle',type=Path)
    p.add_argument('frozen_summary',type=Path)
    p.add_argument('output',type=Path,help='New JSON output; never overwrite experiment requests')
    args=p.parse_args()
    root=Path(__file__).resolve().parent
    summary=json.loads(args.frozen_summary.read_text(encoding='utf-8'))
    if isinstance(summary,dict) and 'human_prefix_grounded_draft' in str(summary.get('provenance','')):
        p.error('Use a reviewed, frozen model summary for the formal experiment, not the draft.')
    bundle=json.loads(args.bundle.read_text(encoding='utf-8'))
    config=json.loads((root/'config.json').read_text(encoding='utf-8'))
    requests=build_requests(bundle,summary,config['model'],config['continuation']['max_output_tokens'])
    with args.output.open('x',encoding='utf-8') as f:json.dump(requests,f,ensure_ascii=False,indent=2)
    print('Prepared five requests; no API calls were made.')

if __name__=='__main__':main()
