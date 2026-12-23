# WebShop：怎么运行

所有命令从仓库根目录 `context-dag/` 执行，下面用 PowerShell 7。`python` 指已安装依赖的解释器；建议使用Python 3.12的新虚拟环境。

## 1. 查看和核验已完成的30题

打开 `context_optimization/experiments/webshop/index.html`，题号01—30连续排列，每题包含全部方法。离线核验不访问模型或WebShop：

```powershell
python context_optimization/experiments/webshop/verify.py
```

每题 `cases/<题号_session>/records.zip` 保存完整提示词、原始响应、真实/探索轨迹、配置及实际源码。ReAct固定sample_01作单次基线；Voting@5复用五条完整轨迹，不是重新运行一个额外模型。

## 2. 本机运行条件

- Python和Docker可用。
- 原作者RLM源码在 `context_optimization/experiments/codeqa/rlm/source/rlm/`；LLMCompiler源码在 `context_optimization/llmcompiler/upstream/`。
- WebShop服务使用10k商品、种子233，端口3001。服务源码已迁到`datasets/webshop/server/`，运行覆盖配置在`datasets/webshop/runtime_config/`；大型数据和索引导入到忽略的`context_optimization/datasets/webshop/runtime_data/`。
- REPL镜像为 `sha256:ccc7089399c8bb65dd1fb3ed6d55efa538a3f5e7fca3f5988ac3b5b87e593bf0`。WebShop服务镜像为 `sha256:5be5b79d3968d47efdbc54c133912882f81fb97efbc7943b6f278fba0e317ece`。Git结果包不包含大型商品数据和索引；运行前将同组`data/`与`search_engine/`放入上述`runtime_data/`目录。

```powershell
docker info
docker image inspect context-webshop-runtime:20261223
docker image inspect sha256:ccc7089399c8bb65dd1fb3ed6d55efa538a3f5e7fca3f5988ac3b5b87e593bf0
```

首次建立直接挂载迁移后代码的服务：若3001被旧`context-webshop-10k-20261223`占用，先停止旧服务；保留其数据和历史记录。下面的`$shopProfile`可替换为已核验的同一份大型数据路径。

```powershell
$shopSource = (Resolve-Path context_optimization/datasets/webshop/server).Path
$shopConfig = (Resolve-Path context_optimization/datasets/webshop/runtime_config/utils.py).Path
$shopProfile = (Resolve-Path context_optimization/datasets/webshop/runtime_data).Path
$shopLogs = Join-Path (Resolve-Path context_optimization/experiments/webshop).Path 'runs/server-logs'
New-Item -ItemType Directory -Force $shopLogs | Out-Null
foreach ($mountpoint in @('data', 'search_engine', 'user_session_logs')) {
    New-Item -ItemType Directory -Force (Join-Path $shopSource $mountpoint) | Out-Null
}
docker run -d --name webshop-experiment --memory 4g --cpus 4 `
    -p 127.0.0.1:3001:3000 --env PYTHONDONTWRITEBYTECODE=1 --env PYTHONHASHSEED=233 `
    --mount "type=bind,source=$shopSource,target=/opt/webshop,readonly" `
    --mount "type=bind,source=$shopProfile/data,target=/opt/webshop/data,readonly" `
    --mount "type=bind,source=$shopConfig,target=/opt/webshop/web_agent_site/utils.py,readonly" `
    --mount "type=bind,source=$shopProfile/search_engine,target=/opt/webshop/search_engine,readonly" `
    --mount "type=bind,source=$shopLogs,target=/opt/webshop/user_session_logs" `
    --workdir /opt/webshop --entrypoint python context-webshop-runtime:20261223 `
    -u -c "import random,runpy,sys; random.seed(233); sys.argv=['web_agent_site.app','--log','--attrs']; runpy.run_module('web_agent_site.app',run_name='__main__')"
```

实际依赖版本见 [runtime_dependencies.json](source/runtime_dependencies.json)。运行代码直接放在本实验目录，安装依赖后无需从_local复制代码：

```powershell
python -m venv .venv
. ./.venv/Scripts/Activate.ps1
python -m pip install -r context_optimization/experiments/webshop/requirements.txt
```

## 3. 直接使用实验入口

```powershell
$runtime = 'context_optimization/experiments/webshop'
```

`adapted/run.py`运行ReAct、Voting、Compiler和RLM；`dag_adapted/run.py`运行DAG。也支持模块入口，例如：

```powershell
python -m context_optimization.experiments.webshop.adapted.run --method rlm --session 0
python -m context_optimization.experiments.webshop.dag_adapted.run --session 0
```

不加`--execute`不会调用模型或环境。WebShop环境源码位于`context_optimization/datasets/webshop/environment.py`；原作者RLM与Compiler继续使用仓库内固定源码。配置为`adapted/config.json`和`dag_adapted/dag_config.json`，默认服务地址`http://127.0.0.1:3001`。RLM是一道购物任务一次原生completion，同一个REPL持续操作，FINAL结束整道任务。

密钥只进入当前进程环境：

```powershell
$env:PARATERA_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'API key' -AsSecureString)).Password
```

## 4. 单题运行

本组题目清单是 `context_optimization/datasets/webshop/selection.json`。显示题号01对应原case=0；DAG使用清单里的session，不要把显示题号直接当session。

每次独立运行前重启服务，并等待对应任务页面可访问，以保持相同种子和初始状态：

```powershell
function Reset-WebShop([int]$taskSession) {
    docker restart --time 1 webshop-experiment | Out-Null
    $readyDeadline = (Get-Date).AddSeconds(120)
    while ($true) {
        try {
            Invoke-WebRequest "http://127.0.0.1:3001/fixed_$taskSession" -TimeoutSec 3 | Out-Null
            return
        } catch {
            if ((Get-Date) -gt $readyDeadline) { throw }
            Start-Sleep -Milliseconds 500
        }
    }
}
```

下面五条是同一道题的五种入口，每执行一条之前都运行 `Reset-WebShop 0`：

```powershell
python "$runtime/adapted/run.py" --method react --selection-file context_optimization/datasets/webshop/selection.json --case 0 --execute
python "$runtime/adapted/run.py" --method voting --selection-file context_optimization/datasets/webshop/selection.json --case 0 --execute
python "$runtime/adapted/run.py" --method llmcompiler --selection-file context_optimization/datasets/webshop/selection.json --case 0 --execute
python "$runtime/adapted/run.py" --method rlm --selection-file context_optimization/datasets/webshop/selection.json --case 0 --execute
python "$runtime/dag_adapted/run.py" --session 0 --execute
```

省略 `--execute` 只打印离线说明，不初始化环境或调用模型。`preview.py`用于生成提示词预览：

```powershell
python "$runtime/adapted/preview.py" --method rlm
python "$runtime/dag_adapted/preview.py"
```

## 5. 同一组30题全部运行

沿用上面的 `$runtime` 和 `Reset-WebShop`。下列命令顺序执行整组；每题ReAct五次，其他方法各一次，共270次，调用的是同一批现有入口：

```powershell
$taskSelection = Get-Content -Raw context_optimization/datasets/webshop/selection.json | ConvertFrom-Json
foreach ($taskRow in $taskSelection.cases) {
    foreach ($methodName in @('react', 'voting', 'llmcompiler', 'rlm')) {
        $repeatCount = if ($methodName -eq 'react') { 5 } else { 1 }
        for ($sampleNumber = 1; $sampleNumber -le $repeatCount; $sampleNumber++) {
            Reset-WebShop $taskRow.session
            python "$runtime/adapted/run.py" --method $methodName --selection-file context_optimization/datasets/webshop/selection.json --case $taskRow.case --execute
        }
    }
    Reset-WebShop $taskRow.session
    python "$runtime/dag_adapted/run.py" --session $taskRow.session --execute
}
```

批量并行需要每路独立服务容器和适配目录，只改对应的 `webshop_url`；不要让多个进程共用上面的重启函数去重启同一个服务。增加题目间并行不改变方法内部的原生并行。历史控制器包含已完成选择和固定归档路径，不能直接重启它来覆盖原成绩。

## 6. 输出、预算和计分

新运行统一写入 `$runtime/runs/<method>_<时间>/`，DAG目录以前缀`dag_`区分。主要文件为 `result.json`、`provider/`、`trace.json`或`dag_trace.json`、真实/私有探索记录及源码快照。原归档目录保持不变。

每条轨迹100次模型调用、50次真实动作、100次真实＋探索＋回放总步数；RLM/Compiler另有100次REPL代码执行上限。RLM整题原生30轮及官方兜底；DAG最多12节点、每节点30轮、finalizer32轮。详细值以实际配置为准，不因为输出错误或加并行而增加额度。

模型为DeepSeek-V4.1-Flash、thinking disabled、max_tokens=3072。ReAct/RLM/Compiler/DAG为temperature=0、top_p=1；原生逐步Voting为temperature=1、top_p=0.9、每步5候选。

满分是原生score=1，平均得分是score乘100后的均值。ReAct Voting@5按实际购买的ASIN与已选选项计多数票，未购买弃权，平票选最早sample，不能按reward选最佳轨迹。接口无响应的那次保留但不计成绩，重新开始该条轨迹；格式纠正在当前上下文中完成并占用原预算。普通低分、预算耗尽和未购买不能按成功与否择优重跑。
