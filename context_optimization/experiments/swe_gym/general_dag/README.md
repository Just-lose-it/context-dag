# swe_gym/general_dag 后续轨迹

仅收录每道题最后一次实际执行且接口合格的版本；旧结构/prompt轮次留在本地忽略区。按版本先后选择，不按成功与否选择。

[结果与逐题轨迹](index.html) · [结构化结果](results.json) · [样本](samples.json) · [选择依据](selection.json)

| 题目 | 运行状态 | 原评分 | 调用次数 | 执行节点 |
| --- | --- | --- | ---: | ---: |
| [swe_serialization](cases/swe_serialization/index.html) | failed | 通过 | 64 | 6 |
| [swe_service](cases/swe_service/index.html) | failed | 未通过 | 64 | 3 |
| [swe_dask_6749](cases/swe_dask_6749/index.html) | concluded | 通过 | 20 | 2 |
| [swe_monai_5686](cases/swe_monai_5686/index.html) | failed | 通过 | 100 | 6 |
| [swe_conan_15121](cases/swe_conan_15121/index.html) | concluded | 未通过 | 52 | 5 |

每题保留原始结果、模型请求响应、执行记录、配置、实际提示词与源码快照。原始日志中的历史绝对路径保持原义；来源与SHA-256见provenance.json和artifact_hashes.json。source/是核验快照，不是迁移后即可执行的启动脚本。

运行结束、原评分通过、完整解决原问题分别判断；不把不同示例、预算和数据集混成总准确率。

- **swe_monai_5686**：原冻结官方测试10/10通过，但扩展的3D、多样本、多通道复现失败；运行耗尽100次预算。保留原分数，不能据此称完整修复。

- **swe_conan_15121**：原评分为测试补丁冲突；事后仅产品补丁评分4/4通过，但旧位置参数调用的独立反例失败。三者分别保留。
