"""Validate native model output before the untouched parser or scheduler sees it."""
import ast
import re

from src.llm_compiler.output_parser import ID_PATTERN, LLMCompilerPlanParser
from src.tools.base import Tool


class NativeFormatError(ValueError):
    pass


async def _never_execute(*args):
    raise RuntimeError('Validation must not execute tools')


def validate_plan(text):
    if re.search(r'(?m)^\s*</?[^>\n]*DSML[^>\n]*>', text):
        raise NativeFormatError('DSML tool tags are not a native numbered plan')
    actions = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        line = re.sub(r'\s*<END_OF_PLAN>\s*$', '', line).strip()
        if not line or line.startswith('Thought:') or line == 'Current Plan:':
            continue
        match = re.fullmatch(r'(\d+)\.\s+(.+)', line)
        if not match:
            # Native parser tolerates explanatory prose; never silently drop a
            # malformed numbered action or other tool-call control syntax.
            if re.match(r'\d+\.', line) or line.startswith(('<', '```', '{', '[', 'Observation:', 'Action:')):
                raise NativeFormatError('Invalid action/control line; use one numbered action per line')
            continue
        index, expression = int(match[1]), match[2]
        try:
            call = ast.parse(expression, mode='eval').body
        except SyntaxError as exc:
            raise NativeFormatError('Invalid Python call syntax in numbered action') from exc
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
            raise NativeFormatError('Each numbered action must be repl(...) or join()')
        name = call.func.id
        if name not in ('repl', 'join'):
            raise NativeFormatError('Unknown tool: ' + name)
        if call.keywords:
            raise NativeFormatError('Use positional arguments in the native text plan')
        if name == 'join':
            if call.args:
                raise NativeFormatError('join() takes no arguments')
        else:
            if len(call.args) != 1:
                raise NativeFormatError('repl requires exactly one quoted Python code string')
            try:
                code = ast.literal_eval(call.args[0])
            except (ValueError, TypeError, SyntaxError) as exc:
                raise NativeFormatError('repl argument must be a literal Python string') from exc
            if not isinstance(code, str):
                raise NativeFormatError('repl argument must be a Python string')
            for value in re.findall(ID_PATTERN, expression):
                if not 1 <= int(value) < index:
                    raise NativeFormatError('Dependencies must reference preceding actions in this plan')
        actions.append((index, name))
    if not actions:
        raise NativeFormatError('No numbered actions were found')
    if [index for index, _ in actions] != list(range(1, len(actions) + 1)):
        raise NativeFormatError('Use unique contiguous IDs 1..N for the current plan')
    if [name for _, name in actions].count('join') != 1 or actions[-1][1] != 'join':
        raise NativeFormatError('The plan must end with exactly one join()')
    # Check the exact upstream parser too; do not replace its interpretation.
    parser = LLMCompilerPlanParser([Tool('repl', _never_execute, 'repl(code: str) -> str')])
    try:
        tasks = parser.parse(text)
    except Exception as exc:
        raise NativeFormatError('Upstream parser could not parse this plan: ' + type(exc).__name__) from exc
    if len(tasks) != len(actions) or not tasks[len(actions)].is_join:
        raise NativeFormatError('The full plan did not survive native parsing')
    for task in tasks.values():
        if any(dependency not in tasks or dependency >= task.idx for dependency in task.dependencies):
            raise NativeFormatError('Invalid dependency graph')


def validate_response(value, role):
    try:
        choice = value['choices'][0]
        message = choice['message']
    except (KeyError, IndexError, TypeError) as exc:
        raise NativeFormatError('Missing completion choice/message') from exc
    if message.get('refusal') or choice.get('finish_reason') == 'content_filter':
        raise ValueError('Model refused the request')
    if choice.get('finish_reason') != 'stop':
        raise NativeFormatError('Incomplete response: finish_reason=' + str(choice.get('finish_reason')))
    text = message.get('content')
    if message.get('tool_calls') or not isinstance(text, str) or not text.strip():
        raise NativeFormatError('Expected nonempty native text, not API tool calls')
    if re.search(r'(?m)^\s*</?[^>\n]*DSML[^>\n]*>', text):
        raise NativeFormatError('DSML tool tags are not the required native text protocol')
    if role == 'planner':
        validate_plan(text)
    elif role == 'joinner':
        controls = re.findall(r'(?m)^Action:\s*(Finish|Replan)\(([^\n]*)\)\s*$', text)
        if len(controls) != 1:
            raise NativeFormatError('Return exactly one native Action: Finish(...) or Action: Replan(...)')
    return text


def repair_prompt(role, reason):
    if role == 'planner':
        instruction = (
            'Return a complete native LLMCompiler text plan: numbered repl("Python code") actions '
            'and exactly one final numbered join(). Use unique consecutive IDs 1..N, '
            'one action per line, one quoted code string per repl, and valid preceding $id references. '
            'Do not output DSML/XML tool tags, JSON actions, invented observations, or a final answer. '
            'No actions from the invalid response were executed. Regenerate the entire current plan; '
            'keep the original question and observations already supplied.'
        )
    elif role == 'joinner':
        instruction = (
            'Return native text with Thought: followed by exactly one Action: Finish(<digit>) '
            'or Action: Replan(<reason>). Do not output DSML/XML or tool calls. '
            'Use the observations already supplied; executed tool calls will not be repeated.'
        )
    else:
        instruction = 'Return a complete plain-text response in the requested format; do not emit tool tags.'
    return 'The previous response was incomplete or invalid. ' + reason + '. ' + instruction
