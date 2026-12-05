# Ordinary loop

`runtime.py` is the reusable classic single-context tool loop. It retains every
message and observation; there is no summary callback, compaction, sub-model call,
subgoal control tool or delegation. A nonempty text-only response ends the task.

`worker_prompt.txt` is the requested control counterpart to the current General
DAG worker prompt. A concrete toy CodeQA example shows ordinary search/read/answer
interaction in one conversation. There is no requirement to declare subgoals,
completion conditions, bounded phases or per-batch phase checks. Shared observation,
evidence and verification language is retained or adapted; DAG-specific controls
are removed. The final-answer
evidence requirement mirrors the DAG finalizer. The original DAG prompt is not edited.

The CodeQA adapter lives in `../dag_loop_comparison/codeqa/`.
