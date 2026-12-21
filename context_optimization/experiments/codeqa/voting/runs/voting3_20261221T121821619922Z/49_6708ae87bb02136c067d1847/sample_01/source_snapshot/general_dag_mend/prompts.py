from pathlib import Path
TEXT = Path(__file__).with_name('prompts_en.md').read_text(encoding='utf-8')
def section(n):
    return TEXT.split('## ' + str(n) + '. ', 1)[1].split('\n',1)[1].split('\n## ',1)[0].strip()
WORKER_INIT_PROMPT = section(1)
WORKER_PROMPT = section(2)
SUMMARY_PROMPT = section(3)
FINALIZER_INIT_PROMPT = section(4)
FINALIZER_PROMPT = section(5)
