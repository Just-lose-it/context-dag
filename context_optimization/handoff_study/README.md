# Handoff公共适配设施

保留 `adapters/` 和 `common/` 供当前CodeQA、SWE-Gym准备与评分复用。保留公共代码不表示提交历史实验结果。

- 当前算法：[general_dag/runtime.py](../general_dag/runtime.py)。
- 可复用输入：[datasets/](../datasets/README.md)，未移动。
- 六题摘要交接对照：[本地统一实验](../_local/summary_handoff/README.md)。
- 其他旧运行：[归档](../_local/archive/20261206/handoff_experiments/)。
- 新运行的默认输出：`../_local/runs/handoff_study/<dataset>/<new-name>/`；每次使用新目录。

新运行保存实际代码快照和清单，再记录配置、请求、观察与结果。历史code_reference不是历史源码的等价证明。旧版本与释放锁保持原字节；要重放历史实验，应按迁移清单在隔离副本恢复所需布局，不能直接修改旧锁后覆盖原运行。

完整规则见[目录维护手册](../ORGANIZATION.md)。
