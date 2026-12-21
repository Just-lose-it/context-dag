# LLMCompiler · CodeQA 50题

**25/50（50%）**。50题仅收录每题最后一次实际运行，包含失败，不按成绩择优。48题产出答案；第22题100次工具预算耗尽，第39题HTTP 429限流未答，均计入50题分母。当前失败原因已替换原180秒超时；原失败与旧轮次继续留在本地，不加入本目录。

[逐题总表](index.html) · [结果](results.json) · [选择来源](selection.json) · [原始文件哈希](original_files.json) · [完整性校验](verification.json)

## 方法与适配边界

直接使用[原版固定提交](../../../llmcompiler/README.md)的Planner、依赖解析、TaskFetchingUnit及主循环；通用规划指令保留。CodeQA题目、证据标准、REPL结果限制和作答要求以同组single loop接口为来源。Planner按原生编号计划调用REPL，独立任务并行，每调用一个独立DAG REPL进程，跨任务通过原生`$id`传观察；Joinner根据累积观察选择Finish或Replan。没有DAG投票、强制停检或额外调查agent。

模型DeepSeek-V4.1-Flash，关闭思考，temperature=0，单次输出3072 tokens。每题100次模型/100次工具总预算，格式恢复占用同一预算，单次接口及REPL超时保持原设置；不自动重试HTTP失败。采用原版支持的非流式模式。31–50题及其他完成题在180秒诊断上限内自然结束；最终22、39题按用户授权移除单题总时限重跑。后续runner已取消该总时限。50题未重新统一从头运行；前10题参与过适配开发，不作独立保留集估计。

22题最后运行约244秒，62次模型、100次工具后预算耗尽；39题约375秒，63次模型请求、90次工具后429限流。三次接口失败重跑及两次取消总时限重跑均显式保留来源。选定50条轨迹已返回usage **24,256,297 tokens**；包含本版本被替换失败/超时尝试的全部已返回usage **26,579,749 tokens**。失败请求未返回usage，其额外消耗未知，逻辑tokens不等同于费用。

## 目录和验证

- `cases/<id>/`：每题一份最后结果、实际配置、题目、环境、可浏览轨迹和`records.zip`。压缩包保留该次原始请求、响应、工具观察、恢复及实际源码快照，内部字节和原始绝对路径不改写。
- `adapter/`：维护中的适配入口；从临时目录迁入时仅解耦导入与路径。历史执行源码在各题records.zip中，不伪称它们就是迁入后的维护源码。`shared_contract`为不可执行的来源快照；不动态导入旧runner。
- `verify.py`：纯标准库离线核验50题分数、所有压缩文件的逐文件哈希和原版57文件；不请求模型。
- `dependencies.lock.json`、`requirements.txt`：实际依赖版本，不提交依赖安装目录。

从仓库根目录安装依赖后执行：

```powershell
python -m pip install -r context_optimization/experiments/codeqa/llmcompiler/requirements.txt
python context_optimization/experiments/codeqa/llmcompiler/verify.py
python -m unittest discover -s context_optimization/experiments/codeqa/llmcompiler/adapter -p "test_*.py"
python context_optimization/experiments/codeqa/llmcompiler/adapter/run.py --preflight
python context_optimization/experiments/codeqa/llmcompiler/adapter/runner.py --numbers 1 2 3
```

最后一条是真实运行，需要Docker及交互输入API key，密钥不保存；每次新建独立runs目录。导入、预览、离线核验及测试不调用模型。新运行路径与实验源码的导入调整不修改作者算法。19项离线测试覆盖原版并行、原生依赖、重规划、预算、格式恢复和示例位置；测试中的畸形响应fixture为明确标注的回归证据，不是另一份选定题目结果。
