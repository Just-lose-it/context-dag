"""Role-specific benchmark prompts; native algorithm and generic rules stay intact."""
import json
from bootstrap import HERE, PROJECT
from src.llm_compiler.constants import END_OF_PLAN, JOINNER_FINISH, JOINNER_REPLAN

CONTRACT = json.loads((HERE / 'shared_contract/contract.json').read_text(encoding='utf-8'))
COMMON = '\n\n'.join(CONTRACT['shared_blocks'])  # Original shared-source inventory.
_source = next(row for row in CONTRACT['sources'] if row['project_path'].endswith('/single_prompt.txt'))
REFERENCE_PROMPT = (HERE / 'shared_contract' / _source['snapshot']).read_text(encoding='utf-8')


def paragraph(prefix):
    matches = [text for text in REFERENCE_PROMPT.strip().split('\n\n') if text.startswith(prefix)]
    if len(matches) != 1:
        raise ValueError('Shared source paragraph differs: ' + prefix)
    return matches[0]


TASK_REQUIREMENTS = paragraph('original_task defines')
EXAMPLE_QUESTION = paragraph('For example, suppose original_task asks:').split('\n')[0]
EXAMPLE_CAVEAT = paragraph('For example, suppose original_task asks:').split('\n')[-1]
EVIDENCE_REQUIREMENTS = paragraph('Inspect tool results and continue')
ANSWER_REQUIREMENTS = ('Answer original_task using the observed evidence. Distinguish verified completion '
                       'from unresolved requirements. Do not claim success without supporting observations.')
assert ANSWER_REQUIREMENTS in REFERENCE_PROMPT
OUTPUT_LIMIT = paragraph('Each repl execution-result body').split(' Within this single loop,', 1)[0]
OUTPUT_GUIDANCE_PATH = PROJECT / 'context_optimization/experiment_support/repl_output_guidance.txt'
OUTPUT_GUIDANCE = OUTPUT_GUIDANCE_PATH.read_text(encoding='utf-8').strip()
REPL_TOOL_DESCRIPTION = CONTRACT['repl_tool']['function']['description'].replace(
    'Execute Python in this node persistent RLM REPL.',
    'Execute Python in a fresh isolated RLM REPL for this tool call.'
).replace(
    'Variables persist within this node; other nodes have separate namespaces.',
    'Each tool call has a separate node process; imports and variables do not persist between calls.'
) + (' Independent calls can run concurrently; use native $id references to pass prior observations.')

PLANNER_READING_ROUNDS = (
    'You can call repl multiple times across planning rounds to read additional source ranges. '
    'You do not have to exhaust all possible reads in the first plan. End the current batch with '
    'the native join() action. After the batch executes, the joinner inspects the actual observations '
    'and can request Replan when further reading is needed. The next plan can use Previous Plan '
    'observations to locate and inspect additional passages. Each new call still has the full context; '
    'continue from recorded observations, not from Python variables created by a previous call.'
)
JOINNER_READING_ROUNDS = (
    'A truncated result is incomplete evidence, not proof that omitted content is absent. '
    'The observations are the results of the current and previous batches, not necessarily all '
    'source passages needed to answer. You can request additional repl calls through Replan; '
    'the replanner receives prior plans and observations and can read further ranges from the full context. '
    'When required evidence is missing, conflicting, or cut off, use Replan to identify the missing '
    'evidence or source range. Use Finish when the observed evidence supports the answer. '
    'Further reading is available within the existing shared budget; a batch ending is not a requirement to Finish.'
)

PLANNER_CONTEXT = (
    paragraph('The REPL environment is initialized with:') + '\n\n' + OUTPUT_LIMIT + '\n\n' + OUTPUT_GUIDANCE + '\n\n' +
    'REPL plan syntax: repl(code) takes one quoted Python string. Keep each planned action '
    'on one line and escape newlines inside its code string. The executor runs the code; '
    'the planner does not execute Python or receive new observations while writing a plan. '
    'Each repl call runs in its own fresh isolated Python process with the same full context. '
    'Calls do not share imports or variables, including across replanning rounds. '
    'Include all required imports and definitions in each call. Independent calls execute concurrently. '
    'Use native $id references to pass printed evidence from earlier actions in the current plan; '
    'the original scheduler replaces each reference with that action\'s serialized observation. '
    'For successful repl calls this is an object with string fields output and raw_trajectory_ref; '
    'for example, code "prior = $1\\nprint(prior[\"output\"])" reads the earlier output. '
    'Do not assume saved Python state or use state-only dependency comments. '
    'For replanning, use the supplied Previous Plan observations and start current-plan IDs at 1.\n\n'
    + PLANNER_READING_ROUNDS + '\n\n'
    + TASK_REQUIREMENTS + '\n\n'
)
COMMON_AFTER_EXAMPLE = ('\n\n' + EXAMPLE_CAVEAT + '\n\n' + EVIDENCE_REQUIREMENTS
                        + '\n\n' + ANSWER_REQUIREMENTS + '\n')


def repl_action(code):
    return 'repl(' + json.dumps(code) + ')'


_assignment = repl_action(r'print("\n".join(line for line in context.splitlines() if "cfg.optimizer.name =" in line))')
_factory = repl_action(r'print("\n".join(line for line in context.splitlines() if "OPTIMIZERS[" in line))')
_combine = repl_action('assignment = $1\nfactory = $2\nprint(assignment["output"])\nprint(factory["output"])')

PLANNER_EXAMPLES = (
    EXAMPLE_QUESTION + '\n'
    f'1. {_assignment}\n2. {_factory}\n3. {_combine}\n4. join(){END_OF_PLAN}\n'
)
REPLANNER_EXAMPLES = (
    EXAMPLE_QUESTION + '\nPrevious Plan:\n\n'
    '1. repl("print([line for line in context.splitlines() if \'def build_optimizer\' in line])")\n'
    'Observation: ["def build_optimizer(cfg):"]\n'
    'Thought: The function signature alone does not establish which configuration field selects '
    'the implementation. Inspect the configuration assignment and the registry lookup.\n\n'
    'Current Plan:\n\n'
    f'1. {_assignment}\n2. {_factory}\n3. {_combine}\n4. join(){END_OF_PLAN}\n'
)


def organize_planner_prompt(native_prompt, examples):
    """Move only benchmark context to the instruction area; keep native rules verbatim."""
    marker = 'Here are some examples:\n\n'
    if native_prompt.count(marker) != 1:
        raise ValueError('Unexpected upstream example marker')
    native_rules, supplied_examples = native_prompt.split(marker, 1)
    if supplied_examples != examples:
        raise ValueError('Unexpected upstream examples')
    return native_rules + PLANNER_CONTEXT + marker + examples + COMMON_AFTER_EXAMPLE


JOINNER_REPLAN_EXAMPLE = (
    EXAMPLE_QUESTION + '\n'
    'repl("print([line for line in context.splitlines() if \'def build_optimizer\' in line])")\n'
    'Observation: ["def build_optimizer(cfg):"]\n'
    'Thought: The signature does not show which field selects the implementation. '
    'The configuration assignment and registry lookup still need to be read.\n'
    'Action: Replan(Inspect the configuration assignment and the optimizer registry lookup '
    'to establish which field selects the implementation.)\n'
)

JOINNER_EXAMPLE = (
    EXAMPLE_QUESTION + '\n'
    + _assignment + '\n'
    'Observation: In config.py, cfg.optimizer.name = args.optimizer.\n'
    + _factory + '\n'
    'Observation: In optim.py, return OPTIMIZERS[cfg.optimizer.name](params).\n'
    'Thought: The assignment stores the selection in optimizer.name, and the factory uses '
    'that same field as the registry key.\nAction: Finish(0)\n'
)

JOINNER_PROMPT = (
    'Solve a question answering task with interleaving Observation, Thought, and Action steps. '
    'Here are some guidelines:\n'
    '  - Thought needs to reason about the question based on the Observations in 1-2 sentences.\n\n'
    + OUTPUT_LIMIT + '\n\n' + JOINNER_READING_ROUNDS + '\n\n'
    + TASK_REQUIREMENTS + '\n\n' + JOINNER_REPLAN_EXAMPLE + '\n'
    'After that follow-up plan returns the additional observations:\n'
    + JOINNER_EXAMPLE + COMMON_AFTER_EXAMPLE + '\n'
    'Action can be one of the following types:\n'
    f' (1) {JOINNER_FINISH}(answer): returns the answer and finishes the task. '
    'The answer argument must be exactly the requested number: 0, 1, 2, or 3.\n'
    f' (2) {JOINNER_REPLAN}(reason): requests another plan when the observations are insufficient.\n'
    'The joinner evaluates observations already returned. It does not execute repl itself; '
    'use Replan to ask the planner for the missing investigation.\n'
    'Use the native format:\nThought: <reasoning>\nAction: Finish(<digit>)\n'
    'or:\nThought: <reasoning>\nAction: Replan(<reason>)\n'
)
# A final Replan is recorded as budget exhaustion by the adapter, never a forced guess.
JOINNER_FINAL_PROMPT = JOINNER_PROMPT
