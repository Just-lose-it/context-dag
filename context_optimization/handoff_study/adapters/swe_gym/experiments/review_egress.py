"""Local inspection of precisely allowed one-case inputs; does not send data."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import json
import re
from urllib.parse import urlparse
from .driver import ROOT, load_case, read, write_new


def main():
    config, bundle, _ = load_case(EXPERIMENTS_ROOT / 'swe_gym/_releases/20261203-v1', '10_pydantic__pydantic-8511')
    payload = read(EXPERIMENTS_ROOT / 'swe_gym/_releases/20261203-v1/10_pydantic__pydantic-8511/first_request.offline.json')
    text = json.dumps({'payload': payload, 'allowed_history': bundle['history_nodes']}, ensure_ascii=False)
    report = {
        'case': bundle['instance_id'], 'public_repository': 'pydantic/pydantic',
        'public_issue_or_pr_number': 8511, 'base_commit': config['base_commit'],
        'outbound_contents': ['Public benchmark issue description',
                              'Prefix-only investigation summary and archived public-repository code/tool observations',
                              'New isolated public-repository source views, edits and local test observations',
                              'DAG planning and findings generated for this one task'],
        'api_secret_pattern_present': bool(re.search(r'sk-[A-Za-z0-9]{16,}', text)),
        'host_user_directory_present': 'C:\\Users' in text,
        'evaluator_material_in_payload': 'reference_and_tests' in text or 'evaluator_only' in text,
        'url_domains': sorted({urlparse(u).netloc for u in re.findall(r'https?://[^\s\\"<>]+', text)}),
        'agent_container_network': 'none', 'host_mounts': False,
        'credential_injected_into_container': False, 'model_has_host_filesystem_tool': False,
        'api_target': 'https://llmapi.paratera.com/v1/chat/completions',
        'user_authorization': 'User supplied endpoint and credential, explicitly requested exactly one task and authorized fixes without further questions.',
        'old_results_overwritten': False,
    }
    write_new(EXPERIMENTS_ROOT / 'swe_gym/_validation/pydantic-live-01-egress-review.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
