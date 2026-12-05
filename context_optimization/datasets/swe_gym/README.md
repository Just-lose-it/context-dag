# SWE-Gym数据支持

- environment.py：Docker隔离、原始基线恢复与独立官方测试评分。
- tools.py：从数据记录清洗工具schema，不包含交接方法或提示词。
- selection/：原20题选择与原始交接输入，cases/本地保留。
- prepared/、environment_readiness/：已处理检查点与环境核验，本地保留。
- dag_loop/：从头做题的数据筛选、资格检查和冻结任务。

当前对比控制器在../../experiments/swe_gym/。旧中途交接实验程序已归档到../../_local/archive/20261206_responsibilities/handoff_study/，六题选定结果仍在../../_local/summary_handoff/。
