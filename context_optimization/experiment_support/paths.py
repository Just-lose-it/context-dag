"""Workspace roots, independent of any dataset or experiment."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_ROOT.parent
DATASETS_ROOT = PROJECT_ROOT / 'datasets'
EXPERIMENTS_ROOT = PROJECT_ROOT / 'experiments'
LOCAL_ROOT = PROJECT_ROOT / '_local'
