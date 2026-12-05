"""Canonical paths; no dataset-specific imports."""
from pathlib import Path
STUDY_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = STUDY_ROOT.parents[1]
DATASETS_ROOT = REPO_ROOT / 'context_optimization/datasets'
ADAPTERS_ROOT = STUDY_ROOT / 'adapters'
# New runs are local artifacts. Historical runs are indexed in ORGANIZATION.md.
EXPERIMENTS_ROOT = REPO_ROOT / 'context_optimization/_local/runs/handoff_study'
CONFIG_PATH = Path(__file__).with_name('config.json')
