# CodeQA · 50题输入

两种方法共用同一组50道原始题目。

- `manifest.json`：样本ID、context长度与SHA-256。
- `cases/<id>/public/context.txt`：原始代码文本。
- `cases/<id>/public/question.json`：原始问题与四个选项。
- `cases/<id>/evaluator_only.json`：评分材料，不提供给模型，不挂载到任务沙箱。
- `tools.json`、`editor.py`：common loop环境工具。

[实验结果与设置](../../../experiments/codeqa/README.md)。
