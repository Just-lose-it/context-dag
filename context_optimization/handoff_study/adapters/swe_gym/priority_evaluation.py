"""Offline evaluation for the remaining priority cases; never calls a model."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import json
import xml.etree.ElementTree as ET
from pathlib import Path
ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[3]

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def score(d, patch, out, label, config):
    case = config['case']; number = case[:2]
    name = d.start()
    if patch:
        # Candidate diff is relative to the repository base, including any
        # product edits already present at handoff (notably Conan's signature).
        d.exec(name, ['git','reset','--hard',config['base_commit']])
        p = d.exec(name, ['git','apply','--whitespace=nowarn','-'], input=patch, check=False)
        if p.returncode:
            return {'status':'patch_apply_error','stderr':p.stderr}
    repro_ok = None; repro_exit = None
    if number in ('06','07','11'):
        if number == '11':
            command = ['mypy','--no-incremental','--follow-imports=silent','--show-error-codes','--warn-unused-ignores','--warn-redundant-casts','--strict','--show-traceback','/workspace/python__mypy__0.820/reproduce_error.py']
        else:
            command = ['python','test_lstsq_issue.py' if number == '06' else 'reproduce_error.py']
        p = d.exec(name, ['timeout','-k','5s','60s',*command], check=False, timeout=80)
        (out/(label+'_original_reproduction.txt')).write_text(p.stdout+p.stderr, encoding='utf-8')
        repro_exit = p.returncode
        repro_ok = p.returncode == 0
        if number == '06': repro_ok &= 'Residuals shape is correct.' in p.stdout
        if number == '07': repro_ok &= 'loss.requires_grad: True' in p.stdout
    evaluator = read((REPO_ROOT / 'context_optimization')/'datasets/swe_gym/selection/cases'/case/'evaluator_only/reference_and_tests.json')
    p = d.exec(name,['git','apply','--whitespace=nowarn','-'],input=evaluator['test_patch'],check=False)
    if p.returncode: return {'status':'test_patch_apply_error','stderr':p.stderr}
    expansion_path = DATASETS_ROOT / 'swe_gym/environment_readiness'/case/'test_id_expansions.json'
    expansions = read(expansion_path) if expansion_path.exists() else {}
    tests = list(dict.fromkeys(i for t in evaluator['FAIL_TO_PASS']+evaluator['PASS_TO_PASS'] for i in expansions.get(t,[t])))
    p = d.exec(name,['timeout',str(config['evaluation_timeout_seconds'])+'s','python','-m','pytest','-q','-o','addopts=','--junitxml=/tmp/evaluation.xml',*tests],check=False,timeout=config['evaluation_timeout_seconds']+20)
    (out/(label+'_tests.txt')).write_text(p.stdout+p.stderr,encoding='utf-8')
    xml = d.exec(name,['cat','/tmp/evaluation.xml'],check=False)
    if xml.returncode:return {'status':'harness_error','returncode':p.returncode}
    (out/(label+'_junit.xml')).write_text(xml.stdout,encoding='utf-8')
    nodes = ET.fromstring(xml.stdout).findall('.//testcase')
    failed = [n.attrib['name'] for n in nodes if n.find('failure') is not None]
    errors = sum(n.find('error') is not None for n in nodes)
    skipped = sum(n.find('skipped') is not None for n in nodes)
    targets = {i.split('::')[-1] for t in evaluator['FAIL_TO_PASS'] for i in expansions.get(t,[t])}
    valid = len(nodes)==len(tests) and errors==0 and skipped==0 and p.returncode in (0,1)
    official = valid and not failed and p.returncode==0
    return {'status':'scored' if valid else 'harness_error','tests':len(nodes),'expected_tests':len(tests),'failures':len(failed),'failed_names':failed,'errors':errors,'skipped':skipped,'returncode':p.returncode,'target_passed':valid and not(targets & set(failed)),'regression_passed':valid and not(set(failed)-targets),'regression_test_count':len(tests)-len(targets),'all_official_passed':official,'original_reproduction_passed':repro_ok,'original_reproduction_exit':repro_exit,'original_reproduction_applicable':number in ('06','07','11'),'task_completed':official and repro_ok is not False}
