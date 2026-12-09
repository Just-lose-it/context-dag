"""Verify prepared CodeQA task bytes without depending on an experiment."""
import hashlib
import json
from pathlib import Path

DATA_ROOT = Path(__file__).resolve().parent


def verify(root=DATA_ROOT):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    for rel, expected in manifest['artifacts'].items():
        actual = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError('Prepared data changed: ' + rel)
    return manifest
