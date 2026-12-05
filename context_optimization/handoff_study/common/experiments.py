"""Keep the source used by each new experiment beside its recorded trajectory."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from uuid import uuid4

from .paths import ADAPTERS_ROOT, EXPERIMENTS_ROOT, REPO_ROOT, STUDY_ROOT


def new_run_path(dataset, name):
    """Choose a fresh named folder; creation still refuses existing outputs."""
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    return EXPERIMENTS_ROOT / dataset / (name + '-' + stamp + '-' + uuid4().hex[:8])


def snapshot_code(output, dataset):
    """Archive maintained code once, before any model or environment action.

    Outputs and provider traces stay in output; code/ contains this run's source.
    Never backfill current source as the original source of a historical run.
    Credentials, data, earlier runs and archived scripts are excluded.
    """
    output = Path(output)
    target = output / 'code'
    target.mkdir(exist_ok=False)
    roots = [('adapter', ADAPTERS_ROOT / dataset), ('common', STUDY_ROOT / 'common'),
             ('general_dag', REPO_ROOT / 'context_optimization/general_dag')]
    records = []
    for label, root in roots:
        for source in sorted(root.rglob('*')):
            if not source.is_file() or source.suffix not in ('.py', '.txt'):
                continue
            if any(part in ('archive', '__pycache__') for part in source.relative_to(root).parts):
                continue
            relative = source.relative_to(REPO_ROOT)
            snapshot_path = Path(label) / source.relative_to(root)
            destination = target / snapshot_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            records.append({'path': relative.as_posix(), 'snapshot': snapshot_path.as_posix(),
                            'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()})
    with (output / 'code_manifest.json').open('x', encoding='utf-8') as stream:
        json.dump({'dataset': dataset, 'kind': 'source_snapshot_at_run_start',
                   'created_utc': datetime.now(timezone.utc).isoformat(),
                   'files': records}, stream, indent=2)
        stream.write('\n')
