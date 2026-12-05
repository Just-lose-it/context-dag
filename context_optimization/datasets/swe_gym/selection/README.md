# SWE-Gym 精选 20 条真实执行轨迹

覆盖 9 个仓库，5 类各 4 条，20 个不同任务。候选池为 291 条成功运行记录，按任务 ID 去重后人工选择。

这批是源数据标记成功且有 finish 收尾的原始记录。已核对消息完整性、工具调用参数及调用/返回配对；尚未实际重放环境、运行续接模型或重新评测，不能称为开箱即用的中间状态检查点。

## 20 条清单

|编号|类型|复杂度|任务与阅读入口|消息数|工具调用数|
|---|---|---|---|---:|---:|
|01|表格与数据处理|低|[XML 注释与解析边界](cases/01_pandas-dev__pandas-47504/trajectory.md)|17|7|
|02|表格与数据处理|中|[查询列名与内置函数冲突](cases/02_pandas-dev__pandas-50988/trajectory.md)|39|17|
|03|表格与数据处理|高|[时间差分组中位数与缺失值](cases/03_pandas-dev__pandas-57957/trajectory.md)|61|28|
|04|表格与数据处理|高|[Arrow 整数转字符串出现小数](cases/04_pandas-dev__pandas-57489/trajectory.md)|87|41|
|05|数值计算与机器学习|低|[拼接数组的 axis=None 兼容性](cases/05_dask__dask-8686/trajectory.md)|21|9|
|06|数值计算与机器学习|中|[最小二乘残差的二维情形](cases/06_dask__dask-6749/trajectory.md)|33|14|
|07|数值计算与机器学习|中|[SSIM 损失无法传播梯度](cases/07_Project-MONAI__MONAI-5686/trajectory.md)|21|9|
|08|数值计算与机器学习|高|[图像读写前后元数据不一致](cases/08_Project-MONAI__MONAI-6147/trajectory.md)|73|35|
|09|类型系统与数据模型|低|[to_snake 命名转换边界](cases/09_pydantic__pydantic-8316/trajectory.md)|23|9|
|10|类型系统与数据模型|中|[dataclass 字段 repr=False 失效](cases/10_pydantic__pydantic-8511/trajectory.md)|27|11|
|11|类型系统与数据模型|中|[泛型 Protocol 运算符触发崩溃](cases/11_python__mypy-10308/trajectory.md)|27|13|
|12|类型系统与数据模型|高|[为序列化方法传递 context](cases/12_pydantic__pydantic-8965/trajectory.md)|72|36|
|13|云 API 与状态语义|低|[SESv2 将邮件主题误作正文](cases/13_getmoto__moto-6913/trajectory.md)|13|6|
|14|云 API 与状态语义|中|[IoT 二进制载荷触发解码错误](cases/14_getmoto__moto-6509/trajectory.md)|31|14|
|15|云 API 与状态语义|中|[DynamoDB 索引投影返回多余属性](cases/15_getmoto__moto-5960/trajectory.md)|41|18|
|16|云 API 与状态语义|高|[DynamoDB ADD 数值精度](cases/16_getmoto__moto-7365/trajectory.md)|79|36|
|17|配置与开发工具|低|[配置异常反序列化失败](cases/17_facebookresearch__hydra-2543/trajectory.md)|17|7|
|18|配置与开发工具|中|[配置模板增加 profile_name](cases/18_conan-io__conan-13721/trajectory.md)|23|9|
|19|配置与开发工具|中|[配置文件解码错误处理](cases/19_iterative__dvc-8380/trajectory.md)|27|11|
|20|配置与开发工具|高|[ConanFile.run 支持捕获 stderr](cases/20_conan-io__conan-15121/trajectory.md)|65|30|

## 怎么看和怎么用于实验

每个 cases 子目录包含：

- `trajectory.md`：完整可阅读轨迹，含工具参数和原始观测。
- `raw_record.json`：原始记录，保留 messages、tools、run_id、评测结果。
- `task_environment.json`：问题、仓库、base_commit 和版本。
- `selection.json`：选择理由、统计和建议交接边界，索引从 0 开始。
- `handoff_prefix.json`：只含建议边界前的消息和工具定义，不含后续消息或评测字段。
- `handoff_prefix_normalized.json`：在上述基础上删除 API 导出产生的 null 字段，并为空的工具参数补 object schema；没有改变消息文本，但未验证目标服务的兼容性。
- `replay_plan.json`：前缀里的工具动作清单；没有执行，不能直接冒充 OpenHands 原生事件文件。
- `evaluator_only/reference_and_tests.json`：参考补丁、测试补丁、隐藏测试标识和提示，只供评测，不给交接模型。

建议交接点选在轨迹中段、一个完整工具轮次结束之后。它不是瞬时状态快照，环境仍需恢复到该点。原始记录和完整 Markdown 含后续解法与补丁，实验输入请使用 handoff_prefix 文件。

先恢复 task_environment 指定的初始代码与依赖，再将 replay_plan 适配到匹配版本的工具执行器，重放至边界并核对实际观测。最后分别向下游模型提供完整前缀、摘要或摘要加回查；不要让上下文压缩改变环境恢复所用的动作。若真实观测发生分歧，该边界必须重新核验，不能直接认为恢复成功。

复杂度是人工筛选标签：结合问题语义、检索跨度、工具轮次和返工过程。高复杂度不等于官方题目更难；低复杂度不代表所有模型都容易解决。消息数不是工具调用数，也不是 token 数。

## 筛选边界与排除项

已排除同一 instance_id 的多次运行、API 标明截断的记录、缺少 finish 的运行、工具调用不完整或参数无法解析的记录。尤其没有选择 moto-5587 和 dvc-4075 的长轨迹：它们虽有成功标签，但未正常收尾。仍保留真实错误、错误尝试和修正过程，不将它们清洗成理想轨迹。

此样本按研究用途选择，偏向成功运行，不用于报告整体成功率或作为独立未污染测试集。20 条都来自同一数据源；运行模型见每条 run_id。

可先阅读 01（XML 局部修复）、07（梯度）、11（Protocol 崩溃）、16（数值精度）、20（stderr 功能扩展），比较不同上下文需求。

## 来源与复核

源数据与版本信息见 provenance.json，逐条 SHA-256 见 manifest.json。manifest.csv 可用 Excel 打开。此文件夹只保留最终 20 条，不保留候选池及完整源数据。
