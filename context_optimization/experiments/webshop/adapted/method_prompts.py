"""The shared source task, rendered in each native method's actual protocol."""
from pathlib import Path
import json
import re
from common import ROOT, examples

CONTRACT = (
    'WebShop is an interactive shopping task: search for products, inspect details, select options, and purchase a product according to the user\'s requirements. '
    'The more fully the purchased product satisfies the user\'s requirements, the higher the score. '
    'Use the product detail page as the definitive source of product information. '
    'Only call search[...] on the initial search page; otherwise call click[Back to Search] first. '
    'click[product_id] can only open a product whose link is visible on the current search-results page. '
    'Repeating the same search does not provide new information. '
    'Choose exactly one next WebShop command. Python context contains only public real history '
    'and recorded private investigations, never hidden state. observe() reads current real state '
    'without stepping. explore(command, branch="default") tries one command in a named private '
    'copy; click[Buy Now] is forbidden in private copies; repeated calls with the same branch continue that copy. First use resets and replays '
    'the captured real prefix. '
    'explore_batched([{"branch":"A","commands":["search[bright citrus deodorant]"]}, '
    '{"branch":"B","commands":["search[bright citrus deodorant sensitive skin]"]}]) runs distinct investigations concurrently '
    '(capacity exhaustion returns non-executed feedback). '
    'Copies close at the end of the RLM decision or Compiler tool call; later decisions/tools '
    'start fresh copies from the current real prefix. All exploration results are authoritative=false: private option selections, '
    'navigation, and success never transfer to the real task. Check observe() '
    'before submitting one real command through native FINAL(command) or Finish(command). '
    'Use search[query] or click[visible link or option] command text without quotes or a multi-command plan. '
    'Search-results pagination actions click[Next >] and click[< Prev] are unavailable. Only the real '
    'environment won flag scores success.'
)


COMPILER_CONTRACT = (
    CONTRACT.split('Choose exactly one next WebShop command.', 1)[0].replace(
        'Only call search[...] on the initial search page; otherwise call click[Back to Search] first. ',
        'When submitting a real search[...] command, use the initial search page; otherwise submit click[Back to Search] first. ').replace(
        'Repeating the same search does not provide new information. ', '')
    + 'Use search and explore to inspect all returned items before choosing a purchase; '
    'independent item explorations run concurrently through native task dependencies. '
    'Tools use private copies and return public observations only; private navigation and options never transfer. '
    'Each copy replays the current real prefix and closes after its tool call. Reuse recorded findings in later decisions. '
    'Submit exactly one next real search[query] or click[visible link or option] command through Finish(command); '
    'only the real purchase is scored.'
)


def parse_demo(raw):
    parts = raw.split('\n> ')
    initial = parts[0].rstrip()
    turns = []
    for part in parts[1:]:
        action, _, observation = part.partition('\n')
        turns.append((action.strip(), observation.rstrip()))
    return initial, turns


def render_examples(task_type, config, method):
    # Reuse the exact DAG source-task routes, but render native controls rather
    # than importing graph spawn/yield/read_dag into either baseline.
    from branch_support.source_examples import demonstrations
    rendered, provenance = [], []
    originals = dict(examples(task_type, config))
    for demo in demonstrations(task_type):
        key = demo['key']
        raw = originals[key]
        investigations = []
        for name, records in [('listing', demo['B_private_copy']), ('item', demo['C_private_copy'])]:
            steps = [r for r in records if r['tool'] == 'explore']
            investigations.append({'branch': name, 'commands': [r['arguments']['command'] for r in steps]})
        feedback = [{'branch': name, 'authoritative': False,
                     'observations': [r['returned_observation'] for r in records if r['tool'] == 'explore']}
                    for name, records in [('listing', demo['B_private_copy']), ('item', demo['C_private_copy'])]]
        output = [f'Example task {len(rendered) + 1}:\n' + demo['initial_observation']]
        if method == 'rlm':
            search_command = investigations[0]['commands'][0]
            item_command = investigations[1]['commands'][-1]
            output += ['Root investigates in REPL:',
                       '```repl\nlisting = explore(' + repr(search_command) + ', branch="item")\nprint(listing["latest_observation"])\n```',
                       feedback[0]['observations'][0],
                       '```repl\nitem = explore(' + repr(item_command) + ', branch="item")\nfindings = [listing, item]\nprint(item["latest_observation"])\n```',
                       feedback[1]['observations'][-1],
                       'Root may delegate interpretation of these actual findings:',
                       '```repl\nprint(llm_query("Given real history and private findings, recommend one real command; '
                       'private selections do not transfer.\\n" + context + "\\n" + str(findings)))\nprint(observe())\n```']
        elif method == 'llmcompiler':
            query = investigations[0]['commands'][0][7:-1]
            item_ids = re.findall(r'\[([A-Z0-9]{10})\]', feedback[0]['observations'][0])
            output += ['Planner:', '1. search(' + json.dumps(query) + ')']
            output += [f'{i + 2}. explore("$1", {i})' for i in range(len(item_ids))]
            output += [f'{len(item_ids) + 2}. join()<END_OF_PLAN>',
                       'Search source feedback:\n' + feedback[0]['observations'][0],
                       'Source detail feedback for B078GWRC1J:\n' + feedback[1]['observations'][-1]]
        else:
            raise ValueError(method)
        for i, record in enumerate(demo['D_real_execution']):
            if record['tool'] != 'act':
                continue
            command = record['arguments']['command']
            if method == 'rlm':
                output += ['```repl\nresult = act(' + repr(command) + ')\nprint(result)\n```']
            else:
                output += ['Joinner:', 'Thought: Use private evidence to choose the next step; act from the real state.',
                           f'Action: Finish({command})']
            if method != 'rlm' or record['returned_observation']:
                output += [('Real environment feedback:\n' if method == 'rlm' else 'Host commits that one REAL command; source demonstration feedback:\n') + record['returned_observation']]
        if method == 'rlm':
            output.append('FINAL_VAR(result)')
        output.append('Completion is evaluated from real environment feedback. No private state is merged.')
        rendered.append('\n'.join(output))
        provenance.append({'key': key, 'original': raw, 'adapted': rendered[-1],
                           'note': 'Authored native-method rendering of the same DAG demonstrations and source feedback; not a model run. No won flags invented.'})
    return '\n\n'.join(rendered), provenance


def rlm_prompt(task_type, config):
    reference = (ROOT / 'adapted/prompts/rlm_reference.txt').read_text(encoding='utf-8')
    start_marker = 'When you want to execute Python code'
    end_marker = 'IMPORTANT: When you are done'
    if reference.count(start_marker) != 1 or reference.count(end_marker) != 1:
        raise ValueError('RLM prompt boundaries differ from frozen reference')
    # Retain native context-access guidance; replace the task protocol and examples.
    before = reference.split(start_marker, 1)[0]
    before = re.sub(r'Your context is a str with \d+ total characters, and is broken up into chunks of char lengths: \[\d+\]\.',
                    'Context size metadata is supplied by the runtime for the current history.', before)
    after = (
        'One RLM completion runs the entire shopping task in the same REPL. '
        'act(command) executes one real WebShop action and returns its feedback; only the root REPL can act and purchase. '
        'The runtime executes REPL code after your reply ends; wait for its output before the next decision. '
        'After the real purchase ends the task, return FINAL(answer) or FINAL_VAR(variable_name).'
    )
    demo, records = render_examples(task_type, config, 'rlm')
    replaced = ('When you want to execute Python code in the REPL environment, wrap it '
                'in triple backticks with the repl language identifier.\n\n'
                + CONTRACT.replace('Choose exactly one next WebShop command. ', '').replace(
                    'Check observe() before submitting one real command through native FINAL(command) or Finish(command). ', '').replace(
                    'Copies close at the end of the RLM decision or Compiler tool call; later decisions/tools start fresh copies from the current real prefix. ',
                    'Named private copies persist until this RLM completion ends and retain their captured real prefix. ')
                + '\n\nHere are the shared example adapted to recursive investigation and real execution:\n\n' + demo)
    return before + replaced + '\n\n' + after, records


def compiler_prompts(task_type, config):
    demo, records = render_examples(task_type, config, 'llmcompiler')
    context = (
        COMPILER_CONTRACT + '\n'
        'Search-results pagination actions click[Next >] and click[< Prev] are unavailable.\n'
        'A plan finishes with join(); if evidence is insufficient the joinner requests Replan. '
        'Search results feed independent explore calls through native $id dependencies.\n'
    )
    examples_text = 'Here are the shared task demonstration:\n' + demo + '\n'
    joinner = (
        'Choose the next real action in an interactive WebShop task using Observation, Thought, and Action. '
        'Thought reasons from real feedback and recorded private findings in 1-2 sentences.\n'
        + context + '\n' + demo + '\n'
        'Return exactly one native control: Thought: <reason> followed by '
        'Action: Finish(<one next WebShop command>) or Action: Replan(<missing history evidence>). '
        'Finish ends only this next-action decision, never declares the shopping task successful.'
    )
    return examples_text, joinner, records


def organize_compiler_prompt(native_prompt, examples_text):
    """Place task/tool requirements before the native example section, never inside it."""
    marker = 'Here are some examples:\n\n'
    if native_prompt.count(marker) != 1:
        raise ValueError('Native planner example boundary changed')
    rules, supplied = native_prompt.split(marker, 1)
    if supplied != examples_text:
        raise ValueError('Unexpected supplied planner examples')
    instructions = (
        COMPILER_CONTRACT + '\nIf sufficient evidence is already recorded in the observed history, '
        'join() can use it without repeating tools. If more evidence is needed, use native Replan.\n\n'
    )
    return rules + instructions + marker + examples_text
