# General DAG vs ordinary loop：CodeQA

正式集合：[30题、60次运行总表](results/index.html)，点击题号查看完整配对轨迹。诊断重跑不替换正式结果，第22题原超限失败保留。
最终报告：[Word](report/codeqa_report_pdf_style.docx)。

## 文件职责

| 内容 | 位置 |
| --- | --- |
| 对比控制器、全局预算、方法调用 | experiment.py |
| 中断请求恢复、精确回放 | checkpoint.py |
| 实验条件、提示词与锁 | config.json、prompts/、prompt.lock.json |
| 数据准备、输入校验、评分、沙箱、工具 | ../../datasets/codeqa/ |
| API客户端、JSON记录 | ../../experiment_support/ |
| 正式原始记录、统计、源码和提示词快照 | results/，冻结不覆盖 |
| 报告源文件和最终Word | report/ |
| 新运行输出 | runs/<new-name>/，默认忽略 |

## 检查与新运行

从仓库根目录执行：

```powershell
& D:/a/python.exe context_optimization/experiments/codeqa/experiment.py check
# preflight会操作Docker，不调用模型；run会使用环境变量PARATERA_API_KEY调用模型。
& D:/a/python.exe context_optimization/experiments/codeqa/experiment.py run --cases 01_66f57379821e116aacb33b7a --output context_optimization/experiments/codeqa/runs/NEW_NAME
```

每种方法使用同题原始context、题目与工具，独立只读输入容器。提示词和预算沿用冻结设置，摘要和finalizer计入全局预算。旧实验实际源码见results/source_snapshot/；当前模块职责重构不改写历史快照和锁。

选项命中与严格JSON格式评分分别记录。前4题是探索，第1题早于示例修订；第1题等存在题目证据或唯一性限制，完整分析见results/analysis/。

旧pilot、扩容脚本与诊断记录只在本地归档；其他对话生成的飞书文件不纳入本次实验提交。维护规则见[手册](../../ORGANIZATION.md)。
