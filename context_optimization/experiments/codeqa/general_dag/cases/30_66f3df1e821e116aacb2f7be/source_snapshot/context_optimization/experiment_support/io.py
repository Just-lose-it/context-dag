"""Local JSON records, hashes and supervised-run stop signal."""
import hashlib
import json

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_new(path, value):
    with path.open('x', encoding='utf-8') as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write('\n')

class ControllerStop(BaseException):
    """Stop before pending tools and scoring while allowing cleanup."""
