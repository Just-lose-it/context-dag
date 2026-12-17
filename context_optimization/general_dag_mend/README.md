# General DAG with mend

独立保存当前证据状态维护版；原 `../general_dag/` 和本地探索记录继续保留。本目录未加入讨论中的信息掩蔽或专家投票架构。

## 运行机制

节点选择子目标，调查后通过 `spawn` 委派或 `yield` 结束；系统生成结构化摘要。finalizer 可查询记录、修订证据状态、补查并继续裁决。

摘要条目包含 `observation`、`kind`、`state`、`evidence_refs`、`depends_on`、`supersedes`。`item_id` 和 `revision` 由程序维护，状态为 `supported / uncertain / withdrawn`。

- `read_dag()` 读取图和当前摘要；`node_ids` 展开节点轨迹；`item_ids` 展开条目、必要依赖、原始证据及更新记录。两种选择参数互斥，没有 `verbose`。
- `mend` 以 `item_id`、`state`、`reason`、`evidence_refs` 修订条目，可选 `replacement_id` 指向已有替代条目。必要依赖失去支持时，程序将受影响条目递归改为 `uncertain`，不自动恢复支持。
- 修订保留原 observation 和原始轨迹；新的理由和证据进入更新记录。状态代表已登记判断，不构成程序对语义正确性的证明。没有语义合并、RAG 或 masking。

## 文件职责

`runtime.py` 负责调度与工具集成；`findings.py` 负责索引、引用和状态；`prompts_en.md` 保留当前五段提示词，由 `prompts.py` 加载。`request_contract.py` 处理模型接口，`recovery.py` 提供精确请求前缀恢复。`legacy_runtime.py` 原样保留作为 `function_tool` 的依赖；其旧运行器和旧提示词不是本版入口。

CodeQA 配置、运行入口和选定轨迹位于 `../experiments/codeqa/general_dag_mend/`，数据准备与评分仍位于 `../datasets/codeqa/`。模型凭证从环境变量读取。

## 来源与验证

来源为 `_local/general_dag_mend/` 的当前默认版本 `finalizer_review_user_edit + no_secondary_inference`，最初基于用户指定的 `w_20261217T081949450265Z` 实际运行快照。此次整理仅展开包目录并调整 runtime、测试的相对导入，算法和提示词未改变；逐文件哈希见 `promotion.json`。历史运行使用其各自冻结快照，不以本目录替代原始证据。

从仓库根目录运行：

```powershell
python -m pytest -q context_optimization/general_dag_mend/test_mend.py --import-mode=importlib
```

测试验证证据引用、自动编号、状态传播、替代关系、提示词示例、工具协议、补查和恢复，不调用模型。
