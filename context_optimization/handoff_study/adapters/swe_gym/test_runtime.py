"""Offline invariants and fake-executor ReAct checks, not SWE success tests."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import json
from pathlib import Path
import unittest
from context_optimization.handoff_study.adapters.swe_gym.prepare import DATA, ROOT, nodes_from_prefix
from context_optimization.handoff_study.adapters.swe_gym.runtime import History, METHODS, initial_messages, run

class HandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cuts=json.loads((DATASETS_ROOT / 'swe_gym/cuts.json').read_text(encoding='utf-8'))
        cls.bundles=[json.loads((DATASETS_ROOT / 'swe_gym/prepared'/r['case']/'bundle.json').read_text(encoding='utf-8')) for r in cls.cuts]
    def test_all_cuts_are_exact_complete_prefixes(self):
        for row,b in zip(self.cuts,self.bundles):
            raw=json.loads((DATA/'cases'/row['case']/'raw_record.json').read_text(encoding='utf-8'))
            flattened=[m for n in b['history_nodes'] for m in n['messages']]
            self.assertEqual(flattened,raw['messages'][2:row['cut']])
            self.assertEqual(b['original_task'],raw['messages'][1]['content'])
            self.assertFalse(b['environment_verified'])
    def test_split_parallel_batch_rejected(self):
        row=self.cuts[10]
        raw=json.loads((DATA/'cases'/row['case']/'raw_record.json').read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):nodes_from_prefix(raw['messages'][:14])
    def test_summary_requests_have_only_prefix(self):
        for row,b in zip(self.cuts,self.bundles):
            request=json.loads((DATASETS_ROOT / 'swe_gym/prepared'/row['case']/'summary_request.json').read_text(encoding='utf-8'))
            payload=json.loads(request['messages'][1]['content'])
            self.assertEqual(set(payload),{'original_task','history_nodes'})
            self.assertEqual(payload['history_nodes'],b['history_nodes'])
            for fact in b['summary_draft']['verified_findings']:
                self.assertTrue(all(i<row['cut'] for i in fact['message_indices']))
                for nid in fact['node_ids']:
                    n=next(n for n in b['history_nodes'] if n['id']==nid)
                    self.assertTrue(any(n['start_message']<=i<n['end_exclusive'] for i in fact['message_indices']))
    def test_access_matrix_and_unknown_ids(self):
        b=self.bundles[10];nodes=b['history_nodes']
        for method in ('no_history','full_history','summary_only'):
            with self.assertRaises(PermissionError):History(nodes,method).read({})
        self.assertEqual(History(nodes,'summary_verbose').read({'verbose':True})['nodes'],nodes)
        with self.assertRaises(ValueError):History(nodes,'summary_verbose').read({'node_ids':['H001']})
        h=History(nodes,'summary_nodes')
        self.assertEqual(h.read({'node_ids':['H001']})['nodes'],[nodes[0]])
        with self.assertRaises(ValueError):h.read({'node_ids':['H999']})
        with self.assertRaises(ValueError):h.read({'verbose':True})
        self.assertNotIn('messages',h.read({})['index'][0])
    def test_initial_context_is_method_scoped(self):
        b=self.bundles[10];summary={'memo':'fixed identical summary'}
        for method in METHODS:
            ctx=json.loads(initial_messages(b,method,summary)[1]['content'])
            self.assertEqual('history_nodes' in ctx,method=='full_history')
            self.assertEqual('summary' in ctx,method.startswith('summary'))
            self.assertNotIn('summary_draft',ctx)
            if method.startswith('summary'):self.assertEqual(ctx['summary'],summary)
    def test_provider_requests_keep_modes_separate(self):
        from context_optimization.handoff_study.adapters.swe_gym.requests import build_requests
        config=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
        requests=build_requests(self.bundles[10],{'memo':'frozen'},config['model'])
        self.assertEqual(set(requests),set(METHODS))
        for method,request in requests.items():
            names={t['function']['name'] for t in request['tools']}
            self.assertEqual('read_history' in names,method in ('summary_nodes','summary_verbose'))
            self.assertEqual(request['thinking'],{'type':'disabled'})
            context=json.loads(request['messages'][1]['content'])
            self.assertEqual('history_nodes' in context,method=='full_history')

    def test_source_schema_null_padding_removed(self):
        from context_optimization.handoff_study.adapters.swe_gym.runtime import environment_tools
        raw=self.bundles[10]['environment_tools']
        clean=environment_tools(raw)
        shell=next(t for t in clean if t['function']['name']=='execute_bash')
        props=shell['function']['parameters']['properties']
        self.assertEqual(set(props),{'command'})
        self.assertNotIn('enum',props['command'])
        editor=next(t for t in clean if t['function']['name']=='str_replace_editor')
        self.assertIn('view',editor['function']['parameters']['properties']['command']['enum'])
        self.assertIsNone(raw[0]['function']['parameters']['properties']['command']['enum'])

    def test_editor_roundtrip_and_path_boundary(self):
        import tempfile
        from context_optimization.handoff_study.adapters.swe_gym.container import editor as mod
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            with patch.object(mod,'ROOT',root),patch.object(mod,'STATE',root/'undo.json'):
                target=str(root/'example.py')
                mod.editor({'command':'create','path':target,'file_text':'a=1\n'})
                mod.editor({'command':'str_replace','path':target,'old_str':'a=1','new_str':'a=2'})
                self.assertIn('a=2',mod.editor({'command':'view','path':target}))
                mod.editor({'command':'undo_edit','path':target})
                self.assertEqual(Path(target).read_text(),'a=1\n')
                with self.assertRaises(ValueError):mod.editor({'command':'view','path':str(root.parent/'outside.py')})
                with self.assertRaises(ValueError):mod.editor({'command':'str_replace','path':target,'old_str':'missing','new_str':'new'})
    def test_api_endpoint_and_redirect_limits(self):
        from context_optimization.handoff_study.adapters.swe_gym.live_preflight import Client,NoRedirect
        c=Client('test-key',{'base_url':'https://unapproved.invalid'},ROOT)
        with self.assertRaises(ValueError):c.call({},'not_sent')
        with self.assertRaises(RuntimeError):NoRedirect().redirect_request(None,None,302,'',{},'https://unapproved.invalid')

    def test_summary_budget_uses_prepared_request(self):
        from context_optimization.handoff_study.adapters.swe_gym.live_preflight import summary_payload
        payload=summary_payload({'messages':[], 'max_output_tokens':3072},{'model':'example'})
        self.assertEqual(payload['max_tokens'],3072)
        self.assertEqual(payload['model'],'example')

    def test_windows_tail_filter_does_not_reach_mypy_args(self):
        import tempfile
        from unittest.mock import patch
        from context_optimization.handoff_study.adapters.swe_gym.run_windows_pilot import Executor
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            executor=Executor(root,root)
            with patch('context_optimization.handoff_study.adapters.swe_gym.run_windows_pilot.execute_python',return_value={'exit_code':2,'stdout':'one\ntwo\nthree\n','stderr':''}) as child:
                result=executor.shell('python -m mypy reproduce_error.py 2>&1 | tail -2')
                self.assertEqual(child.call_args.args[2],['reproduce_error.py'])
                self.assertEqual(result['exit_code'],2)
                self.assertEqual(result['stdout'],'two\nthree')
            with self.assertRaises(ValueError):executor.shell('python -m mypy file.py | another-program')
            with self.assertRaises(ValueError):executor.path('../other-task')

    def test_environment_gate(self):
        with self.assertRaises(RuntimeError):run(self.bundles[0],'no_history',None,None)
    def test_loop_reads_then_executes_new_observation(self):
        b=self.bundles[10];responses=iter([
            {'tool_calls':[{'id':'a','type':'function','function':{'name':'read_history','arguments':'{"node_ids":["H001"]}'}}]},
            {'tool_calls':[{'id':'b','type':'function','function':{'name':'execute_bash','arguments':'{"command":"fresh-check"}'}}]},
            {'content':'Done with limited verification.'}])
        seen=[]
        def complete(messages,tools):
            seen.append(messages);return next(responses)
        def execute(name,args):
            self.assertEqual(args,{'command':'fresh-check'});return {'stdout':'FRESH_EXECUTOR_OUTPUT'}
        out=run(b,'summary_nodes',complete,execute,summary={'memo':'frozen'},environment_verified=True)
        self.assertEqual(out['environment_calls'],1)
        self.assertEqual(out['history_calls'],1)
        self.assertIn('FRESH_EXECUTOR_OUTPUT',seen[-1][-1]['content'])
    def test_no_history_cannot_dispatch_history(self):
        def complete(messages,tools):
            return {'tool_calls':[{'id':'x','function':{'name':'read_history','arguments':'{}'}}]}
        with self.assertRaises(PermissionError):run(self.bundles[0],'no_history',complete,None,environment_verified=True)

if __name__=='__main__':unittest.main()
