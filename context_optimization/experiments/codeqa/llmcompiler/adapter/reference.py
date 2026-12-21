"""Use maintained common interfaces; never execute historical runner snapshots."""
from pathlib import Path
from context_optimization.ordinary_loop.runtime import BudgetExceeded, FINAL_FORMAT_CORRECTION
from context_optimization.ordinary_loop.tools import repl_tool
from context_optimization.general_dag_mend.response_utils import extract_numeric_choice
from context_optimization.experiment_support.client import NoRedirect
from context_optimization.experiments.codeqa.ordinary_loop.client import write
from context_optimization.experiments.codeqa.ordinary_loop.choice_extraction import extract
from context_optimization.experiments.codeqa.ordinary_loop.codeqa_adapter import task_text
from context_optimization.experiments.codeqa.question_dag import repl_environment as env

HERE = Path(__file__).resolve().parent / 'shared_contract/reference'
