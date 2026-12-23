# CodeQA：怎么运行

从仓库根目录 `context-dag/` 执行以下PowerShell 7命令。`python`指已安装依赖的解释器；建议使用Python 3.12的新虚拟环境。本文件说明现有入口，不改写已完成50题的代码、提示词或成绩。

## 1. 数据和环境

统一50题是 `context_optimization/datasets/codeqa/final50/manifest.json` 注册的题目。每题输入在 `cases/<id>/public/context.txt` 和 `public/question.json`；`evaluator_only.json`只在模型轨迹结束后由主机评分，不挂载给模型。大型输入不随Git归档，运行前必须恢复同一组本地数据，不能以截断文本替换。

需要Python、Docker，以及原运行REPL镜像：

```powershell
docker info
docker image inspect sha256:ccc7089399c8bb65dd1fb3ed6d55efa538a3f5e7fca3f5988ac3b5b87e593bf0
python -m venv .venv
. ./.venv/Scripts/Activate.ps1
python -m pip install -r context_optimization/experiments/codeqa/requirements.txt
```

该requirements包含Compiler、RLM及JSON校验依赖；不需要本机的`.dependencies`缓存。原作者代码已随仓库保存，不需要安装另一个同名rlm包。运行代码不依赖`_local`；先将同组50题原始输入放到上面的数据目录，并按manifest核对context哈希。

```powershell
$env:PARATERA_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'API key' -AsSecureString)).Password
```

模型和接口由各方法config指定：DeepSeek-V4.1-Flash、`https://llmapi.paratera.com/v1`、thinking disabled、单次最多3072 tokens。Voting使用temperature=1、top_p=0.9，其他当前方法使用temperature=0。

## 2. 先离线核验已归档结果

```powershell
python -m context_optimization.experiments.codeqa.question_dag.verify
python -m context_optimization.experiments.codeqa.ordinary_loop.verify
python context_optimization/experiments/codeqa/llmcompiler/verify.py
python -m context_optimization.experiments.codeqa.voting.verify context_optimization/experiments/codeqa/voting/runs/voting3_20261221T120300612330Z
python -m context_optimization.experiments.codeqa.voting.verify_extend context_optimization/experiments/codeqa/voting/runs/voting5_20261221T124452184444Z
```

这些命令不调用模型。Voting@3的另外两个批次路径见[voting/README.md](voting/README.md)。RLM既有结果核验见[rlm/verification.json](rlm/verification.json)，新入口的路径、提示词及预算迁移核验见[rlm/adapter/verification.json](rlm/adapter/verification.json)。

## 3. 当前提问交接DAG

单题使用完整case ID，输出到新的时间戳目录：

```powershell
python -m context_optimization.experiments.codeqa.question_dag.run_case --case 01_66f57379821e116aacb33b7a
```

配置在 `question_dag/codeqa_config.json`，当前核心是 `context_optimization/general_dag_mend/`。新输出在 `question_dag/runs/`，不会覆盖 `question_dag/cases/` 的50题结果。

整组批跑先生成新的选择文件，然后调用已有批量入口：

```powershell
$manifest = Get-Content -Raw context_optimization/datasets/codeqa/final50/manifest.json | ConvertFrom-Json
@{
    cases = @($manifest.records | ForEach-Object { $_.case })
    case_workers = 3
    node_workers = 4
} | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 context_optimization/experiments/codeqa/question_dag/new_selection.json
python -m context_optimization.experiments.codeqa.question_dag.run_batch --selection new_selection.json --label fresh50
```

批量输出在 `question_dag/batches/fresh50_<时间>/`。`case_workers`控制题目间并行；节点并行、预算和模型参数仍由方法配置决定。不要使用`--resume-from`重放来冒充独立重复试验；全新运行不加恢复参数。

## 4. Ordinary loop + REPL

先检查同一题输入和依赖，再真实运行：

```powershell
python -m context_optimization.experiments.codeqa.ordinary_loop.runner --case 01_66f57379821e116aacb33b7a --preflight
python -m context_optimization.experiments.codeqa.ordinary_loop.runner --case 01_66f57379821e116aacb33b7a
```

执行核心和提示词固定在`ordinary_loop/loop/`，与27/50原实验逐字相同。配置在 `ordinary_loop/config.json`，输出到 `ordinary_loop/runs/`。完整50题可遍历上面的manifest，逐个将case传给同一入口。

## 5. LLMCompiler

```powershell
python context_optimization/experiments/codeqa/llmcompiler/adapter/run.py --preflight
python context_optimization/experiments/codeqa/llmcompiler/adapter/runner.py --numbers 1 2 3
```

`--numbers`是冻结50题清单中的一基位置。跑全部50题：

```powershell
$caseNumbers = 1..50
python context_optimization/experiments/codeqa/llmcompiler/adapter/runner.py --numbers $caseNumbers
```

此入口按原实现通过隐藏输入读取key；即使已设置环境变量，也可能再次提示输入。输出到 `llmcompiler/runs/pilot<N>_<时间>/`，每题一次，原作者Planner、依赖解析、调度与重规划仍来自 `context_optimization/llmcompiler/upstream/`。

## 6. Voting@3和补至Voting@5

当前Voting@3入口接受3、10或37题的连续区间：

```powershell
python -m context_optimization.experiments.codeqa.voting.runner --first 3 --start 1 --preflight
python -m context_optimization.experiments.codeqa.voting.runner --first 3 --start 1 --run
```

原50题分段是1—3、4—13、14—50，对应`--first 3 --start 1`、`--first 10 --start 4`、`--first 37 --start 14`。Voting直接使用`voting/loop/`中原实验逐字保留的代码与提示词；后37题入口仍比对前10题冻结源码与设置。外层ordinary_loop后来的提示词不进入Voting，不关闭任何校验。

已有完整Voting@3池补至Voting@5：

```powershell
python -m context_optimization.experiments.codeqa.voting.extend --preflight
python -m context_optimization.experiments.codeqa.voting.extend --run
```

此命令明确复用当前已归档的150条候选，只新增每题第4、5条，不是全新250条独立重跑。输出到 `voting/runs/` 的新目录。计票只读取最终明确选项，无效票弃权，并列时按最早sample确定，评分才读取标准答案。

## 7. RLM

运行入口已迁到`rlm/adapter/run.py`，复用原执行脚本。原作者固定RLM源码在`rlm/source/rlm/`，直接读取同组50题的完整context及已归档的原始task/system提示词；不再依赖旧的rlm/reproduction工作区。

```powershell
python -m pip install -r context_optimization/experiments/codeqa/rlm/adapter/requirements.txt
python -m context_optimization.experiments.codeqa.rlm.adapter.run --case 01_66f57379821e116aacb33b7a --comparison-sampling --preview
python -m context_optimization.experiments.codeqa.rlm.adapter.run --case 01_66f57379821e116aacb33b7a --comparison-sampling
```

`--preview`只核对输入并保存实际提示词/配置，不导入模型SDK，不调用模型；真实执行去掉它。`--comparison-sampling`保持50题实验的temperature=0、max_tokens=3072。输出在`rlm/runs/<case>_<时间>/`，也可用`--output`指定新的空目录。50题可遍历同一manifest依次调用此入口。

保留整题一次原生completion、depth=1、30轮及原生收尾、20,000字符REPL输出限制和64次总模型调用保护。主指标复用原归档使用的明确最终选项提取器，同时记录原纯数字指标。迁移没有重新运行或改写原37/50成绩。

## 8. 结果口径

既有结果从[README.md](README.md)进入。新运行只写新目录，不替换冻结50题。DAG、loop和Compiler当前模型调用上限为100，RLM为原实验64，Voting每条候选有独立预算；不同方法的具体环境、节点、迭代限制按实际config执行，不默认它们完全相同。

指标是50题明确最终选项正确率；记录中的原始输出、选项提取规则与评分材料分别保留。历史指定复用、超时替换和定向重跑依据见各方法README，不能按新结果是否正确择优替换旧成绩。
