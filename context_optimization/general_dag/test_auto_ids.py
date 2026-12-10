"""Offline protocol tests for automatic IDs and unchanged stage visibility."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build, function_tool, node_id_for_index, WORKER_PROMPT


def action(name,**args):
    return {'content':None,'tool_calls':[{'id':'offline','type':'function',
            'function':{'name':name,'arguments':json.dumps(args)}}]}
def child(scope,sources):return {'assigned_scope':scope,'sources':sources}
def declare():return action('set_subgoal',subgoal='Inspect scope',reason='Offline evidence',completion_condition='Bounded finding recorded')
def summary(ctx):
    text='B_PRIVATE_SUMMARY' if ctx['node']=='B' else 'Recorded '+ctx['node']
    return {'content':json.dumps(dict(status='incomplete',observation=text,unresolved=[],evidence_ids=[]))}
def latest_tool(messages):
    return next(json.loads(m['content'])['result'] for m in reversed(messages) if m['role']=='tool')


class AutoIdTests(unittest.TestCase):
    def drive(self,worker,*,review=None,tools=None,execute=None,**limits):
        module=build(tools or [],execute);trace=[];turns=Counter()
        def complete(messages,available):
            ctx=json.loads(messages[1]['content'])
            if ctx.get('purpose')=='subgoal_summary':return summary(ctx)
            if messages[0]['content']==module.FINALIZER_PROMPT:
                return review(ctx,messages,available) if review else {'content':'done'}
            turns[ctx['node']]+=1
            return worker(ctx,turns[ctx['node']],messages,available)
        answer=module.run('Offline task',complete,trace=trace,**limits)
        return answer,trace

    def test_label_sequence_and_bounds(self):
        self.assertEqual([node_id_for_index(i) for i in [0,1,25,26,51,52,701,702]],['A','B','Z','AA','AZ','BA','ZZ','AAA'])
        for invalid in [-1,True,1.5,'1']:
            with self.assertRaises(ValueError):node_id_for_index(invalid)

    def test_spawn_schema_has_no_model_selected_id(self):
        module=build([],None)
        schema=next(t['function']['parameters'] for t in module.TOOLS if t['function']['name']=='spawn')['properties']['nodes']['items']
        self.assertEqual(set(schema['properties']),{'assigned_scope','sources'})
        self.assertEqual(set(schema['required']),{'assigned_scope','sources'})
        self.assertFalse(schema['additionalProperties'])
        self.assertNotIn('"id":',WORKER_PROMPT)
        self.assertIn('omit id',WORKER_PROMPT)

    def test_sibling_followups_get_distinct_ids_and_trace_mapping(self):
        def worker(ctx,turn,messages,tools):
            if turn==1:return declare()
            node=ctx['node']
            if node=='A':return action('spawn',nodes=[child('left',['A']),child('right',['A'])])
            if node in ('B','C'):return action('spawn',nodes=[child('follow '+node,[node])])
            return action('yield')
        answer,trace=self.drive(worker)
        self.assertEqual(answer,'done')
        self.assertEqual([e['node'] for e in trace if e['event']=='archive'],['A','B','C','D','E'])
        spawns=[e for e in trace if e['event']=='spawn']
        self.assertEqual([[n['id'] for n in e['arguments']['nodes']] for e in spawns],[['B','C'],['D'],['E']])
        self.assertFalse(any(e['event']=='tool_error' for e in trace))
        for e in spawns:self.assertTrue(all('id' not in n for n in e['request_arguments']['nodes']))
        outputs=[e['output']['result'] for e in trace if e['event']=='observation' and e['tool']=='spawn']
        self.assertEqual([o['created'] for o in outputs],[['B','C'],['D'],['E']])

    def test_finalizer_rounds_share_same_id_sequence(self):
        def worker(ctx,turn,messages,tools):return declare() if turn==1 else action('yield')
        def review(ctx,messages,tools):
            if ctx['finalizer_round']==1:return action('spawn',nodes=[child('first review',['A'])])
            if ctx['finalizer_round']==2:
                self.assertEqual(ctx['finalizer_handoffs'][0]['nodes'][0]['id'],'B')
                return action('spawn',nodes=[child('verify one',['B']),child('verify two',['A','B'])])
            self.assertEqual([n['id'] for n in ctx['finalizer_handoffs'][1]['nodes']],['C','D'])
            return {'content':'done'}
        answer,trace=self.drive(worker,review=review)
        self.assertEqual(answer,'done')
        self.assertEqual([e['node'] for e in trace if e['event']=='archive'],['A','B','C','D'])

    def test_invalid_batch_is_atomic_and_does_not_consume_ids(self):
        def worker(ctx,turn,messages,tools):
            if turn==1:return declare()
            if ctx['node']!='A':return action('yield')
            if turn==2:return action('spawn',nodes=[child('valid',['A']),child('invalid',['missing'])])
            if turn==3:
                self.assertEqual(latest_tool(messages)['error'],'invalid_arguments')
                return action('read_dag')
            if turn==4:
                self.assertEqual([n['id'] for n in latest_tool(messages)['nodes']],['A'])
                return action('spawn',nodes=[child('retry',['A'])])
            self.fail('Unexpected turn')
        _,trace=self.drive(worker)
        self.assertEqual([e['node'] for e in trace if e['event']=='archive'],['A','B'])
        self.assertEqual(sum(e['event']=='tool_error' for e in trace),1)

    def test_over_budget_batch_does_not_reserve_names(self):
        def worker(ctx,turn,messages,tools):
            if turn==1:return declare()
            if ctx['node']=='A':
                return action('spawn',nodes=[child('one',['A']),child('two',['A'])] if turn==2 else [child('one',['A'])])
            return action('yield')
        _,trace=self.drive(worker,max_nodes=2)
        self.assertEqual([e['node'] for e in trace if e['event']=='archive'],['A','B'])
        self.assertEqual(sum(e['event']=='tool_error' for e in trace),1)

    def test_legacy_id_is_feedback_then_corrected(self):
        def worker(ctx,turn,messages,tools):
            if turn==1:return declare()
            if ctx['node']=='A':
                request=child('next',['A'])
                if turn==2:request['id']='A'
                return action('spawn',nodes=[request])
            return action('yield')
        _,trace=self.drive(worker)
        self.assertEqual([e['node'] for e in trace if e['event']=='archive'],['A','B'])
        self.assertEqual(sum(e['event']=='tool_error' for e in trace),1)

    def test_empty_spawn_still_returns_feedback(self):
        def worker(ctx,turn,messages,tools):
            if turn==1:return declare()
            if ctx['node']=='A':return action('spawn') if turn==2 else action('spawn',nodes=[child('next',['A'])])
            return action('yield')
        _,trace=self.drive(worker)
        self.assertEqual([e['node'] for e in trace if e['event']=='archive'],['A','B'])
        self.assertEqual(sum(e['event']=='tool_error' for e in trace),1)

    def test_global_budget_still_counts_summary_and_reviews(self):
        module=build([],None);calls=[]
        def complete(messages,tools):
            calls.append(1);ctx=json.loads(messages[1]['content'])
            if ctx.get('purpose')=='subgoal_summary':return summary(ctx)
            if messages[0]['content']==module.FINALIZER_PROMPT:return action('read_dag')
            return declare() if len(messages)==2 else action('yield')
        with self.assertRaisesRegex(RuntimeError,'^model_budget_exhausted$'):
            module.run('task',complete,max_turns=128)
        self.assertEqual(len(calls),64)

    def test_visibility_live_metadata_but_prior_stage_archives_only(self):
        snapshots={}
        probe=function_tool('probe','Inspect evidence.',{},[])
        def execute(name,args):return {'text':'B_PRIVATE_RESULT'}
        def worker(ctx,turn,messages,tools):
            node=ctx['node']
            if node=='A':return declare() if turn==1 else action('spawn',nodes=[child('branch B',['A']),child('branch C',['A'])])
            if node=='B':
                if turn==1:return declare()
                if turn==2:return action('probe')
                if turn==3:return action('check_subgoal',complete=True,reason='Observed')
                return action('spawn',nodes=[child('follow B',['B'])])
            if node=='C':
                if turn==1:
                    self.assertEqual([m['node_id'] for m in ctx['history']],['A'])
                    self.assertNotIn('nodes',ctx)
                    return action('read_dag')
                if turn==2:
                    graph=latest_tool(messages);snapshots['C_graph']=graph
                    by_id={n['id']:n for n in graph['nodes']}
                    self.assertEqual(by_id['B']['assigned_scope'],'branch B')
                    self.assertEqual(by_id['B']['status'],'expanded')
                    self.assertIn('subgoal',by_id['B'])
                    self.assertEqual(by_id['D']['status'],'pending')
                    self.assertEqual(by_id['D']['assigned_scope'],'follow B')
                    self.assertEqual([s['node_id'] for s in graph['summaries']],['A'])
                    self.assertNotIn('B_PRIVATE',json.dumps(graph))
                    return declare()
                if turn==3:return action('read_dag',node_ids=['B'])
                self.assertIn('previous-stage',latest_tool(messages)['error'])
                snapshots['C_cannot_expand_B']=latest_tool(messages)
                return action('yield')
            if turn==1:
                self.assertEqual([m['node_id'] for m in ctx['history']],['A','B','C'])
                return declare()
            if turn==2:return action('read_dag',node_ids=['B'])
            snapshots['D_can_expand_B']=latest_tool(messages)
            self.assertIn('B_PRIVATE',json.dumps(latest_tool(messages)))
            return action('yield')
        answer,trace=self.drive(worker,tools=[probe],execute=execute)
        self.assertEqual(answer,'done')
        self.assertEqual(set(snapshots),{'C_graph','C_cannot_expand_B','D_can_expand_B'})


if __name__=='__main__':unittest.main()
