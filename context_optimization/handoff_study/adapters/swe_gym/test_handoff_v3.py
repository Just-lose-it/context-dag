"""Offline access, evidence, budget and append-only context checks for v3."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import json
from pathlib import Path
import unittest
from context_optimization.handoff_study.adapters.swe_gym import handoff_v3 as v3
ROOT=Path(__file__).resolve().parent
REPO_ROOT=ROOT.parents[3]

class V3Tests(unittest.TestCase):
    def setUp(self):
        self.case='15_getmoto__moto-5960'
        self.bundle=json.loads((DATASETS_ROOT / 'swe_gym/prepared'/self.case/'bundle.json').read_text(encoding='utf-8'))
        self.summary=json.loads((EXPERIMENTS_ROOT / 'swe_gym/_versions/v3_subgoal_handoff/summaries'/(self.case+'.json')).read_text(encoding='utf-8'))
    def test_all_six_summaries_are_prefix_only_and_complete(self):
        for path in (EXPERIMENTS_ROOT / 'swe_gym/_versions/v3_subgoal_handoff/summaries').glob('*.json'):
            summary=json.loads(path.read_text(encoding='utf-8'))
            bundle=json.loads((DATASETS_ROOT / 'swe_gym/prepared'/summary['case']/'bundle.json').read_text(encoding='utf-8'))
            v3.validate(bundle,summary)
            self.assertEqual({n for s in summary['subgoals'] for n in s['evidence_node_ids']},{n['id'] for n in bundle['history_nodes']})
            self.assertEqual(summary['provenance']['api_calls'],0)
    def test_retrieval_returns_exact_atomic_nodes_without_execution(self):
        store=v3.SubgoalHistory(self.bundle,self.summary)
        ids=[s['id'] for s in self.summary['subgoals'] if s['id']!='S00']
        reply=store.read({'subgoal_ids':ids})
        known={n['id']:n for n in self.bundle['history_nodes']}
        for node in reply['nodes']:self.assertEqual(node,known[node['id']])
        self.assertEqual(len(reply['nodes']),len({n['id'] for n in reply['nodes']}))
        with self.assertRaises(ValueError):store.read({'subgoal_ids':['future']})
        with self.assertRaises(ValueError):store.read({'subgoal_ids':[ids[0],ids[0]]})
        with self.assertRaises(ValueError):store.read({'node_ids':['H010']})
    def test_current_task_identity_and_fact_scope_are_checked(self):
        import copy
        bad=copy.deepcopy(self.summary);bad['instance_id']='other'
        with self.assertRaises(ValueError):v3.validate(self.bundle,bad)
        bad=copy.deepcopy(self.summary);bad['subgoals'][0]['findings'][0]['message_indices']=[self.bundle['cut']]
        with self.assertRaises(ValueError):v3.validate(self.bundle,bad)
    def test_all_downstream_messages_remain_and_no_summary_model_is_called(self):
        requests=[];executions=[]
        def complete(messages,tools):
            if requests:self.assertEqual(messages[:len(requests[-1])],requests[-1])
            requests.append(messages)
            if len(requests)==1:
                self.assertEqual(messages[0]['content'],v3.SYSTEM)
                return {'content':'Need exact prior evidence','tool_calls':[{'id':'history1','function':{'name':'read_history','arguments':'{"subgoal_ids":["S01"]}'}}]}
            if len(requests)==2:return {'content':'Inspect current state','tool_calls':[{'id':'env1','function':{'name':'execute_bash','arguments':'{"command":"echo observation"}'}}]}
            self.assertIn('original tool output retained',messages[-1]['content'])
            return {'content':'Finished offline fake task'}
        def execute(name,args):executions.append((name,args));return {'stdout':'original tool output retained'}
        result=v3.run(self.bundle,self.summary,complete,execute,environment_verified=True)
        self.assertEqual(len(requests),3);self.assertEqual(len(executions),1)
        self.assertEqual(result['history_calls'],1);self.assertEqual(result['environment_calls'],1)
        self.assertFalse(result['downstream_compression'])
    def test_environment_gate_and_history_budget(self):
        with self.assertRaises(RuntimeError):v3.run(self.bundle,self.summary,None,None)
        def reply(messages,tools):return {'tool_calls':[{'id':'h','function':{'name':'read_history','arguments':'{}'}}]}
        result=v3.run(self.bundle,self.summary,reply,None,environment_verified=True,max_history_calls=0)
        self.assertEqual(result['status'],'history_budget_exhausted')
        self.assertEqual(result['history_calls'],0)
    def test_summary_only_has_same_summary_without_history_permission(self):
        def complete(messages,tools):
            self.assertNotIn('read_history',[t['function']['name'] for t in tools])
            self.assertEqual(json.loads(messages[1]['content'])['handoff'],self.summary)
            return {'content':'done'}
        v3.run(self.bundle,self.summary,complete,None,method='summary_only',environment_verified=True)

if __name__=='__main__':unittest.main()
