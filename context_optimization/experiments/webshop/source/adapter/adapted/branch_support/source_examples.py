"""Shared source task, rendered as compact parallel exploration and real execution."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
from common import PROMPTS
PREFIXES = {'webshop': 'webshop'}


def source_steps(raw):
    parts = re.split(r'^Action: ', raw, flags=re.M)
    steps = []
    for part in parts[1:]:
        command, _, observation = part.partition('\n')
        if not command.startswith('think['):
            steps.append((command.strip(), re.sub(r'^Observation: ?', '', observation.strip())))
    return parts[0].strip(), steps


def call(tool, **arguments):
    return {'tool': tool, 'arguments': arguments}


def demonstrations(task_type):
    source = json.loads(PROMPTS.read_text(encoding='utf-8'))
    result = []
    for index in (0,):
        key = 'webshop_0'
        initial, steps = source_steps(source[key])
        goal = initial.split('Instruction:', 1)[1].split('[Search]', 1)[0].strip()
        listing_steps, item_steps = steps[:1], steps[:2]
        def trial(pairs):
            return [{**call('explore', command=command), 'returned_observation': observation}
                    for command, observation in pairs]
        real = [{**call('act', command=steps[i - 1][0], expected_revision=revision),
                 'returned_observation': steps[i - 1][1]}
                for revision, i in enumerate(range(1, len(steps) + 1))]
        result.append({'key': key, 'initial_observation': initial, 'original_goal': goal,
            'A': [call('read_dag'), call('spawn', nodes=[
                {'question': f'For the goal "{goal}", what do the search results establish about item titles and prices? Investigate with explore only and report the observations?', 'sources': ['A']},
                {'question': f'For the goal "{goal}", what does inspecting the candidate item establish about its available options? Use explore only, then spawn a new execution node with B and C as sources?', 'sources': ['A']}])],
            'B_private_copy': trial(listing_steps) + [call('yield', answer=listing_steps[-1][1])],
            'C_private_copy': trial(item_steps) + [call('read_dag'), call('spawn',
                answer=item_steps[-1][1], nodes=[{
                    'question': f'For the goal "{goal}", after reading B and C records and checking the real state, which real actions should you execute? Choose and execute them yourself; private-copy option selections do not transfer?',
                    'sources': ['B', 'C']}])],
            'D_real_execution': [call('read_dag', node_ids=['B', 'C']), call('observe')] + real + [
                call('yield', answer='Real action feedback is recorded; task completion is determined by the real environment.')]})
    return result


def task_examples(task_type):
    return json.dumps(demonstrations(task_type), ensure_ascii=False, separators=(',', ':'))
