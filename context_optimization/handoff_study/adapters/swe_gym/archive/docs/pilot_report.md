# mypy-10308 首次预实验

**结论：API/交接预检发现并修复了实际问题；尚未完成真实代码修复续跑。**

同题交接点 cut=16，原前缀包含复现崩溃及三份源码读取；不包含后续修复。模型为 Paratera 返回的 DeepSeek-V4.1-Flash，全部已记录响应 reasoning_tokens=0。

## 实际问题与处理

1. 摘要输出上限 1536 导致 finish_reason=length；重试 3072 后正常结束，实际输出 1821 tokens。已提高公共配置和各题请求上限。失败尝试保留，不当成功摘要。
2. 原始工具 schema 的 enum:null、空 property、finish parameters:null 导致 HTTP 400。新增共享 environment_tools 清理函数，请求生成和 ReAct 运行时共用；在线重试五种方式均成功，新增回归测试。
3. 模型摘要把 checker.py 的事实引用到同节点中另外两条工具返回，并有过强措辞。原候选保留，修订稿另存 summary_frozen_reviewed.json，所有首轮方法共享这份修订摘要。已加强提示词要求精确到工具返回；仍需要语义审核，不能仅凭索引有效判定正确。
4. 首轮五种方式均选择现场查看代码/复现文件，可检索两组均未自然调用历史工具。这不是效果结论。补充继续已有工作、非从头重启的共同提示词；此次改动尚未在线复测。

## 已执行的五种首轮请求

|方式|输入 tokens|输出 tokens|首轮工具|
|---|---:|---:|---|
|full_history|19416|143|execute_bash, execute_bash|
|no_history|3093|129|execute_bash, execute_bash|
|summary_nodes|4891|136|execute_bash, execute_bash|
|summary_only|4797|136|execute_bash, execute_bash|
|summary_verbose|4880|136|execute_bash, execute_bash|

这些命令只由模型提出，没有实际执行；没有使用原轨迹后缀伪造工具输出。verbose 强制探测验证了全历史查询调用与本地返回。选节点接口已通过离线测试，但此次在线强制探测没有完成。强制探测与 agent 自主行为分别记录。

已落盘 HTTP 成功响应 8 次（含截断摘要尝试）；累计输入 77933 tokens，输出 4069 tokens。计数不包含未落盘请求，也不推算金额；账单以供应商为准。

## 未完成与阻塞

Docker Linux engine 管道不存在，WSL 返回 E_ACCESSDENIED；已有 Docker Desktop 启动尝试未使引擎就绪。不能将 environment_verified 改为 true 直接绕过。未下载/运行目标环境，未执行改代码、复现或官方测试。

自动审批两次拒绝继续读取实测进程，理由为未授权的 Visual Studio telemetry 端点及无法确认的载荷。无法从现有证据判定该请求的具体来源或载荷。脚本已限制唯一 Paratera URL 并禁止重定向；第二次拒绝后未新增联网尝试。保留已经生成的本地结果，不将未完成请求记为通过。

继续完整试验需要先在本机启动 Docker Desktop 并确认 Linux engine 就绪，同时解除上述运行阻塞。之后先恢复和校验 mypy 基准提交及 reproduction 文件，独立克隆同一快照后续跑；不要直接使用主机 shell 执行模型生成命令。

## 文件

- runs/mypy-10308-preflight-02/：两次摘要响应、候选与人工修订冻结稿、引用审核。
- runs/mypy-10308-api-only-03/：修复前 HTTP 400 证据。
- runs/mypy-10308-api-only-04/：五种首轮请求和真实模型响应、verbose 探测记录。
- pilot_result.json：机器可读结果。

所有请求日志均不含 Authorization header 或 API key。原 selected-20 数据未修改。

## 用户启动 Docker 后的复查及本地入口

用户已启动 Docker Desktop，复查从“管道不存在”变为 `Access is denied`：当前沙箱没有访问 `dockerDesktopLinuxEngine` 命名管道的权限。没有继续重复启动，也没有尝试绕过沙箱。

已准备 `run_local_pilot.py` 与 `container/`。在普通本机 PowerShell、仓库根目录执行：

```powershell
& '..\.rlm-runtime\python.exe' 'context_optimization\handoff_study\run_local_pilot.py' --build
```

默认仅跑此题的 summary_nodes 方法（可用 --method 更换），交互式隐藏输入密钥。先构建便携镜像并核验原始 AssertionError；再在独立评估容器确认官方任务目标测试确实失败，才会调用模型。Agent 容器无网络、无 host mount、不含摘要档案/原后缀/评估补丁。结束后导出候选补丁，并在另一个容器应用官方 test_patch 运行指定测试。容器最终清理，构建镜像保留以便重试。

**此入口尚未构建或执行，不能称已跑通。** 镜像为 Python 3.9 便携兼容试验环境，不是原 SWE-Gym 镜像；安装依赖或基线不匹配会在调用模型之前停止。目标任务 PASS_TO_PASS 为空，单个目标测试通过也不能声称完整回归通过。固定基准提交与脚本内容、镜像 ID、安装包版本和新工具观察均会落盘。

当前 13 项本地测试通过，包括 schema 去空、API 地址限制、禁止重定向、编辑器修改/撤销与路径边界。另已把题面直接给出修复式的 06 题降为简单对照。
