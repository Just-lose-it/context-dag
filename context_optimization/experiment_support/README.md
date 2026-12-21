# 跨实验公共支持

| 文件 | 用途 |
| --- | --- |
| client.py | 当前授权模型端点的API传输与服务端usage记录；不包含密钥 |
| io.py | JSON读取、哈希、只创建新记录及停止信号 |
| paths.py | 仓库、数据集、实验和本地目录的公共路径 |
| repl_output_guidance.txt | 各方法共有的REPL输出控制提醒：先限制匹配数再打印，并控制片段长度及总输出 |

不放题目选择、数据集评分、方法专属提示词或旧交接实验逻辑。公共REPL说明供维护中的single loop（Voting复用）、DAG、RLM提示词适配及LLMCompiler共同使用；一致性检查位于LLMCompiler适配测试。代码提交Git；模型请求日志、凭据和运行输出不放这里。
