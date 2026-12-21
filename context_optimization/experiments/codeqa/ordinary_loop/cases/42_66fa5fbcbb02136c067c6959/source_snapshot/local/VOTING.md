# Voting@3 前5题试跑

用户最新范围：只跑冻结final50清单的前5题，每题3次完整single loop并行，共15条轨迹。题目之间顺序执行；不自动扩大至10题或50题。

入口为 `run_voting.py`，复用 `run.py` 的single loop、提示词、纯数字格式纠正、REPL、选项提取器和每条100次模型/100次环境调用预算。采样参数覆盖为 `temperature=1.0, top_p=0.9`，关闭思考，单次输出上限3072。原 `config.json` 的temperature=0保持原样。

三个样本使用独立Python进程、Model实例、Docker容器、REPL及日志目录。独立调查过程中不交换信息，全部结束后仅计最终选项。无效答案弃权；全无效计错；平票按预先固定的sample_01、02、03顺序选最先出现的并列最高票选项。三票四选一仍可能出现1:1:1，必须单列平票，不能按标准答案裁决。

结果写入 `runs/voting3_<UTC时间>/`：protocol记录输入哈希、代码哈希及实际配置；每题有sample_01至03的完整轨迹及vote.json；summary.json累计统计。API认证头不写日志。标准答案仅用于轨迹结束后的评分。

离线检查：

```powershell
.\.rlm-runtime\python.exe local/aligned_comparison/test_alignment.py
.\.rlm-runtime\python.exe local/aligned_comparison/test_voting.py
.\.rlm-runtime\python.exe local/aligned_comparison/run_voting.py --first 5 --preflight
```

正式启动需要可访问的Docker、PATH中存在docker.exe，以及 `PARATERA_API_KEY`。已有密钥文件也可以通过 `--key-file <用户提供的文件路径>` 读取；不要把密钥值写入命令参数或日志。

```powershell
.\.rlm-runtime\python.exe local/aligned_comparison/run_voting.py --first 5 --run
```

截至准备完成，7项原有离线测试、3项新增投票/参数测试和5题输入核验通过。尚未启动模型调用：等待当前运行环境的API密钥。离线验证不代表已获得投票成绩。
