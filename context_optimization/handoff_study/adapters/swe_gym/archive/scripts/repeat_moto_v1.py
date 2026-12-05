"""One exact Moto v1 summary_nodes repetition; no summary generation."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study import compare_priority as driver
from context_optimization.handoff_study.live_preflight import Client

def main():
    driver.select('15');source=driver.OUT
    old_first=driver.read(source/'summary_nodes/call_001.json')['request']
    class ExactFirstClient(Client):
        def call(self,payload,label):
            if not self.calls and payload!=old_first:raise RuntimeError('First request differs from original v1; refuse paid call')
            return super().call(payload,label)
    out=ROOT/'runs/moto-original-v1-nodes-repeat-01'
    out.mkdir(exist_ok=False);(out/'summary').mkdir()
    (out/'summary/frozen.json').write_bytes((source/'summary/frozen.json').read_bytes())
    config=driver.read(source/'experiment.lock.json')
    config.update(methods=['summary_nodes'],order=['summary_nodes'],scope='One independent repetition of original Moto v1 summary_nodes. Initial request must exactly match the saved original; no retrieval-based early stop.')
    driver.write(out/'experiment.lock.json',config)
    driver.write(out/'repeat_manifest.json',{'original_run':str(source),'adapter_sha256':driver.sha(Path(__file__)),'original_first_request_file_sha256':driver.sha(source/'summary_nodes/call_001.json'),'summary_reused_byte_for_byte':True,'summary_api_calls':0,'changes':'Output directory and one-arm scheduling only. Prompt, tools, model parameters, summary, image and limits unchanged.','first_request_equality_checked_before_sending':True})
    driver.OUT=out;driver.Client=ExactFirstClient
    driver.run_arms()
    first=driver.read(out/'summary_nodes/call_001.json')['request']
    assert first==old_first
    driver.write(out/'result.json',{'first_request_identical':True,'metrics':driver.read(out/'summary_nodes/metrics.json'),'summary_api_calls':0})

if __name__=='__main__':main()
