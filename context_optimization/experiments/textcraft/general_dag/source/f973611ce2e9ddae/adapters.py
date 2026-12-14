"""Dataset I/O only; unchanged DAG, bash/editor schemas and model settings."""
from pathlib import Path
from datetime import datetime
import json,shlex,sys,threading
ROOT=Path(__file__).resolve().parent;DATA=Path('D:/datasets/discovery_tasks_20261210')
sys.path.insert(0,str(DATA/'runtime'))
from sandbox import FileBox,read,write
from evaluate import extract,norm
START_LOCK=threading.Lock()
class WorldBox(FileBox):
    def __init__(self,case,image,out):
        super().__init__(case,image,out);self.env=None;self.latest={};self.score_value=0;self.done=False;self.action_count=0
    def start(self):
        metadata=super().start();spec=self.case['native']
        with START_LOCK:
            if self.case['dataset']=='TextCraft':
                from textcraft import TextCraft
                self.env=TextCraft(minecraft_dir=str(DATA/'runtime/textcraft/data'));obs,info=self.env.reset(seed=spec['seed'])
                assert self.env.goal==spec['goal'] and obs==spec['initial_observation']
                self.latest=dict(observation=obs,score=0,done=False,moves=0)
            else:
                from scienceworld import ScienceWorldEnv
                self.env=ScienceWorldEnv(envStepLimit=spec['native_env_step_limit'])
                self.env.load(spec['task_name'],spec['variation'],spec['simplifications'],generateGoldPath=False);obs,info=self.env.reset()
                assert self.env.get_task_description()==spec['description']
                self.latest=dict(observation=obs,look=info['look'],inventory=info['inv'],score=info['score'],done=False,moves=info['moves'])
        write(self.out/'native_initial.json',self.latest)
        return metadata|dict(native_simulator=self.case['dataset'],native_state_outside_container=True,gold_actions_exposed=False,version=self.case['source']['version'])
    def execute(self,name,args):
        command=args.get('command','') if name=='execute_bash' else ''
        try:parts=shlex.split(command)
        except ValueError:parts=[]
        # Normalize a common shell prefix without executing arbitrary shell code on host.
        cwd='/testbed'
        if len(parts)>=4 and parts[0]=='cd' and parts[2]=='&&' and parts[1] in ('/testbed','/testbed/data'):
            cwd=parts[1];parts=parts[3:]
        if len(parts)>=2 and parts[0] in ('python','python3') and parts[1] in ('data/world.py','./data/world.py','world.py','./world.py'):
            candidate=cwd.rstrip('/')+'/'+parts[1].removeprefix('./')
            if candidate=='/testbed/data/world.py':parts[1]=candidate
        if len(parts)>=3 and parts[0] in ('python','python3') and parts[1]=='/testbed/data/world.py' and not any(x in parts for x in (';','&&','|','||')):
            method=parts[2]
            if method=='observe':result=self.latest
            elif method=='help':
                if self.case['dataset']=='TextCraft':result=dict(actions=['inventory','get COUNT ITEM','craft COUNT ITEM using COUNT INGREDIENT, COUNT INGREDIENT'],recipes='See initial_observation.txt; do not change recipe output counts.')
                else:
                    term=' '.join(parts[3:]).lower();valid=self.env.get_valid_action_object_combinations()
                    result=dict(usage='help optionally accepts a substring filter for native valid actions.',templates=self.env.get_possible_actions(),valid_actions=[a for a in valid if not term or term in a.lower()])
            elif method=='act' and len(parts)>=4:
                action=' '.join(parts[3:])
                if self.done:result=self.latest|dict(error='Native episode already terminated; no reset or further actions allowed.')
                else:
                    self.action_count+=1
                    if self.case['dataset']=='TextCraft':
                        obs,reward,terminated,truncated,info=self.env.step(action);self.done=bool(terminated or truncated);self.score_value=max(self.score_value,float(reward));self.latest=dict(observation=obs,reward=reward,score=self.score_value,done=self.done,moves=self.action_count)
                    else:
                        obs,reward,done,info=self.env.step(action);self.done=bool(done);self.score_value=float(info['score']);self.latest=dict(observation=obs,look=info['look'],inventory=info['inv'],reward=reward,score=self.score_value,done=self.done,moves=info['moves'])
                    result=self.latest
                    with (self.out/'native_actions.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(dict(action=action,**result),ensure_ascii=False)+'\n')
            else:result=dict(error='Use observe, help [filter], or act followed by one quoted native action.')
            text=json.dumps(result,ensure_ascii=False)
            return dict(stdout=text[:24000],stderr='',exit_code=0,output_clipped=len(text)>24000)
        if name=='execute_bash' and 'world.py' in command and any(x in command for x in (';', '&&', '|')):
            return dict(stdout='',stderr='Native world command was not executed. Issue one direct python /testbed/data/world.py observe, help, or act command per tool call. A cd /testbed prefix is supported.',exit_code=2,output_clipped=False)
        return super().execute(name,args)
    def native_grade(self):
        expected=1 if self.case['dataset']=='TextCraft' else 100
        return dict(metric='native_goal_reward' if expected==1 else 'native_score',success=self.score_value>=expected,score=self.score_value,expected_score=expected,native_done=self.done,native_actions=self.action_count,final_observation=self.latest)
    def close(self):
        if self.env:
            write(self.out/'native_final.json',self.native_grade())
            try:self.env.close()
            except Exception as exc:write(self.out/'native_close_error.json',dict(error=str(exc)))
        super().close()

def factory(case,image,out):return WorldBox(case,image,out) if case['dataset'] in ('TextCraft','ScienceWorld') else FileBox(case,image,out)
def normalize_value(value):
    text=str(value).strip()
    for fmt in ('%B %d, %Y','%B %d %Y','%d %B %Y','%Y-%m-%d','%b %d, %Y','%d %b %Y'):
        try:return datetime.strptime(text,fmt).strftime('%Y-%m-%d')
        except ValueError:pass
    return norm(text)
def score(case,answer,artifact,box,image,out):
    if isinstance(box,WorldBox):return box.native_grade()
    gold=read(Path(case['public_dir']).parent/'evaluator_only.json')['answer'];obj,strict=extract(answer)
    pred=obj.get('answer') if isinstance(obj,dict) else None
    if isinstance(pred,str):
        try:pred=json.loads(pred)
        except ValueError:pass
    expected={norm(k):normalize_value(v) for k,v in gold.items()}
    given={norm(k):normalize_value(v) for k,v in pred.items()} if isinstance(pred,dict) else {}
    correct=sum(given.get(k)==v for k,v in expected.items());precision=correct/len(given) if given else 0;recall=correct/len(expected)
    return dict(metric='local_normalized_entity_mapping',native_official_metrics=False,strict_json_valid=strict,parsed=obj,prediction=pred,
        success=given==expected,mapping_precision=precision,mapping_recall=recall,mapping_f1=2*precision*recall/(precision+recall) if precision+recall else 0,
        correct_entries=correct,expected_entries=len(expected),predicted_entries=len(given),note='Local exact normalized entity/value/date mapping, not BLEURT or an official LLM judge.')
