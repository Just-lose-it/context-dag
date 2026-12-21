# LLMCompiler 原版

`upstream/`完整保存官方仓库固定提交`a00c9d35507507da70e8c637eee64efc8c1857ae`的57个受版本控制文件，逐字节保留，不带嵌套Git元数据。官方：[SqueezeAILab/LLMCompiler](https://github.com/SqueezeAILab/LLMCompiler)。原作者MIT许可在`upstream/LICENSE`；论文PDF在`paper/`，全部来源与SHA-256见`provenance.json`。

本目录不修改Planner、解析器、调度器或主循环。CodeQA的REPL、模型接口和提示词适配及50题最终结果在[实验目录](../experiments/codeqa/llmcompiler/README.md)。该实验直接导入本目录的原版核心；后续运行所需的基准接口由维护中的公共模块提供。
