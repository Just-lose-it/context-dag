CodeQA 30组正式实验

打开 index.html 查看总表，点击题号查看两种方法完整轨迹。

cases/：按题号整理，每题仅 general_dag 与 loop 两份正式运行。
trajectories/：30个完整轨迹页面。
results.json / summary.json：正式结果与统一统计，不分批次。
prompts/、config.json、tools.json、protocol.json：原提示词、配置和协议。
source_snapshot/：执行源码的一份集中快照。
dataset_manifest.json：数据校验清单；数据仍位于 C:\Users\37919\Desktop\context optimization\context-dag\context_optimization\datasets\codeqa。
verification.json / artifact_hashes.json：核验记录与文件校验值。

不收录诊断重跑、误启动和被替换的调用失败记录。原30组结果未改，原第22题DAG达到32轮上限的失败保留。

最终明确选项正确率与严格JSON评分分开；标准答案未改。
前4题属于前期探索，第1题早于prompt示例修订；不视为完全独立的未见测试。
第1题选项歧义已在分析中指出；第16题原始context缺少所问函数的直接实现证据。
第22题DAG的原始32轮上限失败保留计分。第20、22题的诊断重跑不替换正式结果。
Token为正式轨迹的服务端报告输入与输出之和，包含重复输入；不等同于账单费用。
