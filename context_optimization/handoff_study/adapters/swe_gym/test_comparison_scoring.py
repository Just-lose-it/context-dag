"""Protect research scoring from confusing test failures and harness failures."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from context_optimization.handoff_study.adapters.swe_gym.compare_pydantic import score

class FakeDocker:
    def __init__(self,xml,returncode=0,repro='x(y=3) a(b=1)\n'):
        self.xml=xml;self.returncode=returncode;self.repro=repro
    def start(self):return 'isolated-evaluator'
    def exec(self,name,args,**kwargs):
        if 'reproduce_error.py' in args:return SimpleNamespace(returncode=0,stdout=self.repro,stderr='')
        if 'pytest' in args:return SimpleNamespace(returncode=self.returncode,stdout='test output',stderr='')
        if args[0]=='cat':return SimpleNamespace(returncode=0,stdout=self.xml,stderr='')
        return SimpleNamespace(returncode=0,stdout='',stderr='')

class ScoringTests(unittest.TestCase):
    def evaluate(self,body,returncode=0,repro='x(y=3) a(b=1)\n'):
        data={'test_patch':'tests only','FAIL_TO_PASS':['tests/a.py::target'],'PASS_TO_PASS':['tests/a.py::regression']}
        with tempfile.TemporaryDirectory() as folder,patch('context_optimization.handoff_study.adapters.swe_gym.compare_pydantic.read',return_value=data):
            return score(FakeDocker('<testsuites><testsuite>'+body+'</testsuite></testsuites>',returncode,repro),'',Path(folder),'candidate',{'evaluation_timeout_seconds':180})
    def test_official_pass_does_not_override_failed_reproduction(self):
        r=self.evaluate('<testcase name="target"/><testcase name="regression"/>',repro='x(y=3) a(b=1, c=2)\n')
        self.assertTrue(r['all_official_passed']);self.assertFalse(r['original_reproduction_passed'])
    def test_regression_failure_not_hidden_by_target_pass(self):
        r=self.evaluate('<testcase name="target"/><testcase name="regression"><failure/></testcase>',1)
        self.assertTrue(r['target_passed']);self.assertFalse(r['regression_passed']);self.assertFalse(r['all_official_passed'])
    def test_skipped_or_missing_cases_never_score_success(self):
        for body in ['<testcase name="target"><skipped/></testcase><testcase name="regression"/>','<testcase name="target"/>']:
            r=self.evaluate(body)
            self.assertEqual(r['status'],'harness_error');self.assertFalse(r['all_official_passed'])

if __name__=='__main__':unittest.main()
