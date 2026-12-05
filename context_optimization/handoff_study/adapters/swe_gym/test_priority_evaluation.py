"""Offline checks for reproduction and checkpoint patch scoring."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from context_optimization.handoff_study.adapters.swe_gym.priority_evaluation import score

class DockerStub:
    def __init__(self, body, repro_exit=0):
        self.body=body;self.repro_exit=repro_exit;self.commands=[]
    def start(self):return 'fresh'
    def exec(self,name,args,**kwargs):
        self.commands.append(args)
        code=0;stdout=''
        if 'mypy' in args:code=self.repro_exit
        if 'pytest' in args:code=1 if '<failure' in self.body else 0
        if args[0]=='cat':stdout='<testsuites><testsuite>'+self.body+'</testsuite></testsuites>'
        return SimpleNamespace(returncode=code,stdout=stdout,stderr='')

class PriorityScoringTests(unittest.TestCase):
    def evaluate(self,case,body,repro_exit=0,candidate=''):
        d=DockerStub(body,repro_exit)
        data={'test_patch':'test-only','FAIL_TO_PASS':['tests/test_x.py::target'],'PASS_TO_PASS':[]}
        with tempfile.TemporaryDirectory() as folder,patch('context_optimization.handoff_study.adapters.swe_gym.priority_evaluation.read',return_value=data):
            result=score(d,candidate,Path(folder),'candidate',{'case':case,'evaluation_timeout_seconds':180,'base_commit':'base'})
        return result,d
    def test_mypy_timeout_not_success_even_with_official_pass(self):
        r,_=self.evaluate('11_fake','<testcase name="target"/>',124)
        self.assertTrue(r['all_official_passed']);self.assertFalse(r['task_completed'])
    def test_absent_original_repro_is_explicit(self):
        r,_=self.evaluate('20_fake','<testcase name="target"/>')
        self.assertIsNone(r['original_reproduction_passed']);self.assertTrue(r['task_completed'])
    def test_checkpoint_patch_applied_once_against_base(self):
        _,d=self.evaluate('20_fake','<testcase name="target"/>',candidate='product patch')
        self.assertEqual(d.commands[0],['git','reset','--hard','base'])
        self.assertEqual(d.commands[1][:2],['git','apply'])
    def test_skip_is_harness_error(self):
        r,_=self.evaluate('20_fake','<testcase name="target"><skipped/></testcase>')
        self.assertEqual(r['status'],'harness_error');self.assertFalse(r['task_completed'])
