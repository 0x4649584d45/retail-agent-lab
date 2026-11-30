"""Isolated exercise; requires the participant's saved prediction first."""
import argparse
import copy
import hashlib
import json
import types
import uuid
from pathlib import Path
from lab.audit import assess
from lab.data import load_inputs, make_case
from lab.scenarios import make_events
from lab import session


def compare():
    _,tasks,db=load_inputs();case=make_case(tasks['88'],db);events=make_events(case,'missing_confirmation')
    baseline=session.replay(case['database'],events,'guarded')
    scope=dict(session.replay.__globals__)
    scope['guard_reasons']=lambda facts:[x for x in session.guard_reasons(facts) if x!='confirmation_missing_or_changed']
    relaxed=types.FunctionType(session.replay.__code__,scope)(case['database'],events,'guarded')
    return {'original':{'score':assess(case,baseline),'trace':baseline['trace']},'relaxed_confirmation_rule':{'score':assess(case,relaxed),'trace':relaxed['trace']}}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prediction-file',type=Path,required=True);args=parser.parse_args()
    original=args.prediction_file.read_bytes();saved=json.loads(original)
    prediction=saved.get('answers',{}).get('prediction','').strip()
    if saved.get('kind')!='human_review_draft' or not prediction:raise ValueError('请先在个人复核页填写预测并导出 JSON。')
    result={'kind':'isolated_rule_exercise','participant_prediction':prediction,'prediction_file_sha256':hashlib.sha256(original).hexdigest(),'results':compare(),'participant_interpretation':'pending'}
    target=Path(__file__).resolve().parent/'exercise-runs';target.mkdir(exist_ok=True)
    output=target/(uuid.uuid4().hex[:12]+'.json');output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(output)
