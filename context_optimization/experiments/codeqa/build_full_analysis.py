"""Analyze only the consolidated 30 canonical pairs. No model/API calls."""
from collections import Counter, defaultdict
import html
import json
from pathlib import Path
import statistics
import checkpoint as c

ROOT=c.e.HERE/'results'
OUT=ROOT/'analysis'
TOPICS=['ggplot2应用场景','CoBEVT协同感知','Scanpy单细胞流程','MACP贡献','BLIP注意力类','网站未实现功能','分子动力学精度','人像到叙事图像','Transformers动态加载','V2X-ViT现实因素','STAR协同感知','V2V4Real优势','PiSSA/DoRA/LoftQ scaling','METIS初始划分','Conda Channel.urls','SymPy _monotonic_sign','Vue API地址','numpy.ma apply_along_axis','云存储副本分配','pandas counts矩阵','Androidworld索引0','MFEM BoomerAMG示例计数','BlockMask默认值与枚举','LoRA训练与vLLM部署','Android测试端口冲突','savefig透明颜色恢复','pip Factory辅助函数','求导函数关键字参数','完全图测试范围','HYPRE矩阵创建与组装']
SPLITS={
1:('A只规划，按四个选项分工','B：横向柱状图是否只能coord_flip；C：geom_bar分类计数；D：expansion的add/mult；E：geom_hline跨分面。','按选项并列核查'),
3:('A只规划，将流程拆成三个判断轴','B：10x数据读取与整合顺序；C：scrublet双细胞检测及位置；D：归一化、PCA、邻居图、UMAP/Leiden等顺序。','按流程约束并列核查'),
4:('A先找贡献原文并倾向D，再交叉验证','B：贡献原文及选项对应；C：ConAda、融合配置与压缩实现。','原文与实现交叉核查'),
6:('A只规划，按网站四种功能分工','B：React聊天/倒计时/登录；C：JWT及文件上传下载；D：重置邮件和DB数据来源；E：Docker/nginx/端口。','按选项并列核查'),
7:('A将精度问题分成两组参数','B：cutoff、skin、邻居列表更新；C：时间步长对精度与性能的影响。','按参数机制并列核查'),
8:('A按图像生成流程的阶段分工','B：抠图/人物提取；C：生成模型与提示来源；D：风格化/最终增强。','按处理阶段并列核查'),
10:('A先确定异步与空间校正，再缩小分歧','B：专查“姿态误差”与“传感器异构”的区别。','单子节点继续调查'),
12:('A将题目拆成数据集事实与功能覆盖','B：数据集新颖性、地图、车辆数；C：检测/分类/跟踪/域适应任务。','按证据类型并列核查'),
13:('A按三种方法分工','B：PiSSA scaling；C：DoRA scaling；D：LoftQ scaling。','按方法并列核查'),
14:('A按候选函数分工','B：pmetis/递归划分入口；C：kwayfm与FM refinement候选；D：InitPartition及initial partition注释。','按候选项分组核查'),
15:('A读取Channel.urls源代码','B：利用A提取的代码逐项比较选项。','取证→选项判断'),
16:('A反复寻找实现并确认未找到','B：依据所谓已知行为判断错误选项；任务带有未经源代码证实的前提。','缺证据后的单节点续接'),
17:('A查.env、代理及路由，关键配置未找到','B：根据README与依赖信息输出答案；A的委派已倾向A选项。','取证→带结论倾向的判断'),
18:('A抽取numpy.ma的目标函数','B：按输出形状、标量、迭代方式、dtype核对四选项。','取证→选项判断'),
19:('A抽取调度算法','B：模拟两份副本在pi1/pi2/pi3上的块分配。','算法提取→数值模拟'),
23:('A将两个事实分开查','B：BlockMask的默认BLOCK_SIZE；C：_ModificationType中score修改枚举。','按独立事实并列核查'),
24:('A按四个操作选项分工','B：dpo数据格式/注册；C：模板注册与YAML选择；D：SFT配置；E：vLLM配置/部署。','按选项并列核查'),
27:('A按四个Factory辅助方法分工','B：链接候选/缓存/失败重试；C：yanked版本筛选；D：force-reinstall；E：版本约束交集。','按方法并列核查'),
30:('A把创建和完成两个条件分开查','B：HYPRE_SStructMatrixCreate需要的参数；C：Assemble与SetBoxValues各自职责。','按独立事实并列核查')}

# These are observational diagnoses, not counterfactual causal estimates.
ERRORS={
1:('双方B，标准D；存在多项可支持的疑点',
   'DAG按四选项分工，最终把geom_bar默认计数的明确证据当成B的支持，同时以D缺少直接跨分面描述排除D；loop也承认D可能成立，随后改成“B更明确”。',
   'B的分类计数本身有代码/文档支持，因此不能仅因官方D就断言两方法不懂geom_bar。双方还把“文档示例用mult”误当成“add一定不行”的充分理由。',
   '样本唯一性需要复核；官方计错保留，方法弱点主要是未明确报告多个选项都可能成立、把更强证据当成唯一真值。'),
2:('双方C，标准D',
   '双方从README中的FAX/BEV/数据集结果偏向C，把“有注意力”和“有空间校正”合成“注意力完成空间对齐”；实际STTF路径使用spatial_correction_matrix与warp_affine。',
   '它们已经看到compression/NaiveCompressor，却以“只是可选项、不是主要问题”排除D。D只说考虑通信压力，并没有说它是唯一或主要目标。',
   '确认偏差与附加条件误读：把存在若干相关模块当成选项中因果关系成立；检索命中不等于机制证明。'),
4:('DAG D对，loop B错',
   'A在spawn前已倾向D。B查贡献原文、C查ConAda实现，最后保留D；loop读取同一贡献段，却因B“更完整”而选B。',
   'loop把卷积降维/升维扩充成整个通信架构与双ConAda描述成立。DAG的优势是坚持题目所问贡献，但其distributed/decentralized措辞反驳并不充分。',
   '这是选项解释差异；不能认定spawn是找到D的必要原因，因为root在拆分之前已选中D。'),
6:('双方D，标准C',
   'DAG四路分别核查功能，D节点确认sendMail存在后便将C视为实现；loop同样如此。两者未严格追踪C中的“从数据库取得uuid和email”这个复合条件。',
   'getUsersByUsername查询仅返回uuid/password；收件人to: username来自请求体，而非取回的数据库email字段。端口映射20248:8888也不能单独证明某个公网入站规则必须开放，需知道部署拓扑。',
   '共同弱点是把“存在邮件发送函数”替代为“完整数据来源条件成立”，又对网络部署作额外假设；并非没有找到代码。'),
10:('DAG B对，loop C错',
    'A把B/C差异交给单个B节点。B把infra识别为V2V/V2I标志，最后B；loop持续把infra解释为传感器异构，最终C。',
    'loop observation_008已经读到loc_err_flag与add_loc_noise，仍未修正C。DAG节点也错误声称没有wild_setting或显式噪声注入，说明其正确答案并非来自更全面检索。',
    '聚焦关键差异有帮助，但正确选项不保证解释全部正确。两者都存在局部搜索结果过度概括问题。'),
11:('双方D，标准B；明确的空间/时间关系误读',
    '双方首轮就看到abstract：spatial sub-sampling and temporal mixing；选项D却写temporal subsampling and spatial mixing，二者被对调。两方法都声称“完全匹配”。',
    '同一abstract还明确说过去方法task-specific导致不同任务使用不同信息共享，提出task-agnostic单一协作模块。这比关键词STAR更能支持B。DAG的子目标一开始就偏向核实D，随后自我确认。',
    '词命中很高却忽略修饰关系和反事实细节；带答案倾向的完成条件，使check_subgoal成为确认初判而非检验初判。'),
12:('双方A，标准C；证据缺口与已知反证被忽略',
    'DAG的C节点明确报告没有独立classification benchmark，tracking也有未勾选状态；摘要保留这些限制，finalizer仍将A整体判为支持。loop甚至反复承认classification不成立，最后将它当成“轻微不准确”。',
    'loop还把max_cav=5配置上限当成数据采集车辆数，逻辑不成立。C所需的HD/map data新颖性没有在当前context中找到明确说明。',
    '确定的弱点是忽略合取选项中的一个不成立条件、把未找到当成否定、把配置值当数据事实；标准C的直接证据覆盖也需要人工核查。'),
13:('DAG C错，loop A对',
    'DAG三分支分别查PiSSA、DoRA、LoftQ：PiSSA分支用“没有专属scaling选项”否定，DoRA分支接受共享scaling，判据不一致；PiSSA没有读到关键函数体。',
    'LoftQ摘要28明确否定支持，finalizer29却改成LoftQ支持并选C，未处理跨分支矛盾。loop observation_017读取相邻初始化函数，看到了PiSSA的Sr /= self.scaling和DoRA传入scaling，选A。',
    '这是分解判据漂移与最终综合结论反转，不能归为摘要删掉了否定信息；否定在摘要中实际存在。'),
14:('DAG C对，loop A错',
    'DAG三路查候选，保留metis_InitPartition等名字不存在的发现，最终选C。loop也看到这些缺失，且observation_012返回“initial k-way partitioning using PMETIS”。',
    'loop随后自行声称题目来自METIS 4.x、是已知CodeQA题，用未经当前材料证实的版本记忆把InitPartition映射成A。DAG摘要也承认pmetis字面函数未找到，最终理由仍有推断。',
    'loop的明显弱点是记忆覆盖当前证据；DAG的分工帮助保留排除项，但本题函数名/文件名混用也需谨慎解释。'),
16:('DAG A错，loop C命中标准；直接实现缺失',
    '原始context与准备文件逐字节一致，monotonic_sign出现0次。DAG A反复搜索，再把已知行为的未经验证前提传给B；摘要26标incomplete，摘要32还指出选A的解释薄弱，finalizer仍输出A。',
    'loop也没读到实现，多次尝试从记忆生成代码，最后主要根据C中“first prime factor”的可疑措辞命中C。未取得外部实现。',
    '这不是干净的基于代码检索胜负。样本证据覆盖不足，同时暴露两方法都可能在缺证据时输出确定结论；DAG的警告没有触发补查或更谨慎的最终判断。'),
20:('DAG B错，loop C对',
    'DAG未spawn，只宽泛grep一次便在调用4宣布完成，误认.counts.first()非法，忽略B会保留types列；摘要忠实保留错误，finalizer照搬B。',
    'loop继续读取pivot、first和选列/reshape代码，形成B返回多层列、C先选counts的区分。事后最小pandas验证支持这一结构差异；原实验中没有执行这份事后验证。',
    'worker过早收束与API语义错误是主因；无分支边界、无摘要结论翻转，不能归结为多节点信息丢失。'),
22:('DAG未作答，loop B对；原始运行的预算失败',
    'DAG把整题计数放进A，反复修复拼接文件的边界识别，32轮结束时仍未得出可靠计数，没有spawn。原轨迹中14次check_subgoal、16次实际环境调用，最后一次继续读代码的请求因必须先check而被拒绝。',
    'loop保留连续上下文，用41次模型调用、40次环境调用迭代修正文件分段、去重和miniapp排除，最后列出22个示例。',
    '这是任务粒度、强制检查开销和单节点32轮上限共同作用。全局都设64次并不等于有效检索预算相同；本题不能单独证明DAG的推理能力弱于loop。没有使用诊断重跑。'),
24:('DAG C、loop A，标准D；全局任务约束与样本唯一性问题',
    'DAG四路按选项分工，但B只核对DPO格式文件存在，D把“输入输出位置”机械地当成必须同名的配置字段，E只核对vLLM命令与model_name_or_path存在，未追踪LoRA adapter加载。49次调用后选C。',
    'loop抓住DPO数据不适用于所述SFT流程而选A。当前代码19134–19135确实会拒绝相应训练阶段的ranking数据；vLLM路径15670/15689–15692又把enable_lora/LoRARequest与adapter_name_or_path绑定，支持D的LoRA部署配置不完整这一问题。',
    'DAG弱点是局部“文件/字段存在性”替代端到端适用性、忽略LoRA全局约束。loop选A有代码依据，不能简单称为错误推理；唯一标准D需要对题意和多项可能错误做人工复核。'),
25:('双方B，标准C；选项被改写与题目前提问题',
    '双方读到find_free_ports(start_port=6060+self.idx)及docker_local_port:docker_port，知道左侧宿主端口动态寻找空闲端口。B原文却要求改右侧docker_port。DAG最终把B改述为改docker_local_port；loop先指出B左右不对，后又因它指向docker命令而选B。',
    '这是为选择答案而修补选项，而非原选项被代码支持。当前函数已经会跳过被占用的6060，题目声称必须修改的前提也可能与代码版本不一致；仅凭拼接后的绝对行号不能否认原文件第121行。',
    '能理解局部代码却不能坚持原选项的精确变量名。官方C保留评分，但不宜把此题当作毫无歧义的端口修复样本。'),
29:('DAG C命中标准，loop D计错；测试范围未限定',
    'context至少有三个相关范围：44651 test_complete_graphs遍历5/10/15/20；44740附近TestAllPairsNodeConnectivityApprox夹具仅有K5/K10/K20；103151另一test_complete_graphs仅5/10/15。',
    'DAG凭grep把夹具当作全部完全图测试，宣称没有K15，碰巧匹配标准C；loop读到三种范围后自行指定connectivity那个函数更“canonical”，选D。二者都没有从题目中得到明确的范围限定。',
    '这是歧义检索对象与范围选择问题。DAG官方得分正确不代表其“整个context没有K15”解释正确，loop的范围偏好也没有依据；不能用此题作干净的DAG胜例。')}


def main():
    c.e.verify();OUT.mkdir(exist_ok=True)
    rows=c.e.read(ROOT/'results.json');summary=c.e.read(ROOT/'summary.json')
    decompositions=[];protocol=[];tool_counts=Counter();cost=defaultdict(Counter)
    for r in rows:
        folder=ROOT/r['record_directory'];t=c.e.read(folder/'trajectory.json')
        if r['arm']=='general_dag':
            nodes={};spawns=[]
            for i,q in enumerate(t['requests'],1):
                u=json.loads(q['messages'][1]['content']);node=u.get('node')
                if node and node not in nodes:nodes[node]={'assigned_scope':u.get('assigned_scope'),'sources':u.get('sources'), 'calls':[], 'declared_subgoals':[]}
                if node:nodes[node]['calls'].append(i)
                system=q['messages'][0]['content'];kind='summary' if system==c.e.dag.SUMMARY_PROMPT else 'finalizer' if system==c.e.dag.FINALIZER_PROMPT else 'worker'
                w=c.e.read(folder/'provider'/f'call_{i:03d}.json')
                cost[kind].update({'calls':1,**{k:w['response']['usage'][k] for k in ('prompt_tokens','completion_tokens','total_tokens')}})
                for tc in q['reply'].get('tool_calls') or []:tool_counts[tc['function']['name']]+=1
            for event in t['trace']:
                if event['event']=='subgoal':nodes[event['node']]['declared_subgoals'].append({k:v for k,v in event.items() if k not in ('event','node')})
                if event['event']=='spawn':spawns.append(event)
                if event['event']=='protocol_rejection':protocol.append({'case':r['case'],'node':event['node'],'attempted':event['attempted']})
            decompositions.append({'case':r['case'],'correct':r['content_correct'],'spawn_calls':r['spawn_calls'],'nodes':nodes,'spawn_events':spawns})
        if not r['content_correct']:
            # Also save both arms' full decisions for every divergent/shared-error case.
            pass
    cases=[];pair_counts=Counter()
    for case in sorted({r['case'] for r in rows}):
        arms={r['arm']:r for r in rows if r['case']==case};n=int(case[:2]);d,l=arms['general_dag'],arms['loop']
        pair_counts['both_correct' if d['content_correct'] and l['content_correct'] else 'dag_only' if d['content_correct'] else 'loop_only' if l['content_correct'] else 'both_wrong']+=1
        cases.append({'case':case,'topic':TOPICS[n-1],'expected':d['expected'],'general_dag':d,'loop':l})
        if n not in ERRORS:continue
        text=[json.dumps(c.e.read(c.e.DATA/'cases'/case/'public/question.json'),ensure_ascii=False,indent=2)]
        for arm,r in arms.items():
            t=c.e.read(ROOT/r['record_directory']/'trajectory.json');text.append('\nARM '+arm)
            for i,q in enumerate(t['requests'],1):
                u=json.loads(q['messages'][1]['content']) if arm=='general_dag' else {}
                tag=u.get('node','FINAL' if arm=='general_dag' else 'loop')+('/summary' if u.get('purpose') else '')
                text.append(f'CALL {i} {tag} TEXT '+str(q['reply'].get('content')))
                for tc in q['reply'].get('tool_calls') or []:text.append('TOOL '+tc['function']['name']+' '+tc['function']['arguments'])
        (OUT/f'{n:02d}_decisions.txt').write_text('\n'.join(text),encoding='utf-8')
    metrics={'paired_counts':dict(pair_counts),'dag_tool_requests':dict(tool_counts),'dag_call_costs':{k:dict(v) for k,v in cost.items()},
        'dag_protocol_rejected_batches':len(protocol),'dag_protocol_rejected_tool_calls':sum(len(e['attempted']) for e in protocol),
        'dag_protocol_affected_cases':len({e['case'] for e in protocol}),'protocol_rejections':protocol,
        'splitting_cases':sum(r['spawn_calls']>0 for r in decompositions),'created_children':sum(len(r['nodes'])-1 for r in decompositions),
        'all_children_sources_root_A':all(v['sources']==['A'] for r in decompositions for k,v in r['nodes'].items() if k!='A'),
        'all_spawn_calls_at_root':all(e['node']=='A' for r in decompositions for e in r['spawn_events']),
        'environment_calls':{a:sum(r['environment_calls'] for r in rows if r['arm']==a) for a in ('general_dag','loop')},
        'median_tokens':{a:statistics.median(r['usage']['total_tokens'] for r in rows if r['arm']==a) for a in ('general_dag','loop')}}
    c.atomic(OUT/'dag_decomposition.json',decompositions)
    c.atomic(OUT/'metrics.json',metrics)
    c.atomic(OUT/'error_analysis.json',{'scope':'All 30 original canonical pairs only; no diagnostic reruns; official scores unchanged',
        'errors':{str(n):{'title':p[0],'observations':p[1:]} for n,p in ERRORS.items()},'metrics':metrics})
    # Small original-source excerpts for post hoc evidence checks; not supplied to models.
    ranges={1:[(2870,2878)],2:[(4465,4505),(4520,4527),(4560,4566)],6:[(256,262),(2395,2435)],11:[(1,5)],
            12:[(27,34)],13:[(46942,47010)],14:[(34384,34403)],24:[(19130,19138),(15660,15694)],
            25:[(6774,6783),(7116,7130),(7773,7778)],29:[(44651,44656),(44732,44743),(103151,103159)]}
    evidence=[]
    for n,spans in ranges.items():
        case=next(z['case'] for z in cases if int(z['case'][:2])==n)
        lines=(c.e.DATA/'cases'/case/'public/context.txt').read_text(encoding='utf-8').split('\n')
        evidence.append({'case':case,'excerpts':[{'start':a,'end':b,'text':'\n'.join(f'{i}: {lines[i-1]}' for i in range(a,b+1))} for a,b in spans]})
    case16=next(z['case'] for z in cases if z['case'].startswith('16_'))
    evidence.append({'case':case16,'literal_monotonic_sign_occurrences':(c.e.DATA/'cases'/case16/'public/context.txt').read_text(encoding='utf-8').count('monotonic_sign')})
    c.atomic(OUT/'source_evidence.json',evidence)
    style='<meta charset="utf-8"><style>body{font:17px/1.8 system-ui;max-width:1500px;margin:30px auto;padding:20px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:8px}th{background:#edf2f8}pre{white-space:pre-wrap;overflow-wrap:anywhere}details{margin:12px}summary{cursor:pointer}</style>'
    parts=[style,'<title>CodeQA完整结果、错误分析与DAG拆分</title><h1>30组CodeQA：完整正式结果与轨迹分析</h1>',
        '<p>只使用统一整理的60次正式记录；诊断重跑不参与。原标准答案和评分未修改。下文将官方计错与实际推理缺陷、样本证据问题分开讨论。</p>',
        '<p><a href="../index.html">正式结果入口</a> · <a href="#errors">全部错误分析</a> · <a href="#split">逐题DAG拆分</a> · <a href="source_evidence.json">事后核对的原始代码证据</a></p>',
        '<h2>总体结果</h2><pre>'+html.escape(json.dumps(summary['aggregate'],ensure_ascii=False,indent=2))+'</pre>',
        '<p>双方各19/30；15题共同正确、7题共同计错、各4题单独正确。DAG总token比loop高约53%，模型调用593对269；实际环境调用332对378。DAG的73次摘要与29次finalizer直接消耗667,708 token（DAG总量约14.6%）；worker部分仍有3,919,483 token。此拆账不等于移除摘要后的反事实实验。</p>',
        '<h2>30题完整结果</h2><table><tr><th>题号</th><th>内容</th><th>标准</th><th>DAG</th><th>loop</th><th>DAG spawn</th><th>DAG调用/loop调用</th><th>DAG tokens</th><th>loop tokens</th></tr>']
    for z in cases:
        d,l=z['general_dag'],z['loop'];case=z['case']
        parts.append(f"<tr><td><a href=\"../trajectories/{case}.html\">{case[:2]}</a></td><td>{z['topic']}</td><td>{z['expected']}</td><td>{d['explicit_answer'] or '未作答'} {'✓' if d['content_correct'] else '✗'}</td><td>{l['explicit_answer'] or '未作答'} {'✓' if l['content_correct'] else '✗'}</td><td>{d['spawn_calls']}</td><td>{d['model_calls']}/{l['model_calls']}</td><td>{d['usage']['total_tokens']:,}</td><td>{l['usage']['total_tokens']:,}</td></tr>")
    parts.extend(['</table><h2 id="errors">15道至少一方计错的题：逐题分析</h2>'])
    for n,p in ERRORS.items():
        case=next(z['case'] for z in cases if int(z['case'][:2])==n)
        parts.append(f'<h3>第{n:02d}题：'+html.escape(p[0])+'</h3>')
        parts.extend('<p>'+html.escape(s)+'</p>' for s in p[1:])
        parts.append(f'<p><a href="../trajectories/{case}.html">本题全部API请求、回复、工具结果和事件</a> · <a href="{n:02d}_decisions.txt">按调用排列的完整决策</a></p>')
    parts.extend(['<h2 id="split">DAG实际拆分</h2>',
        '<p>19题spawn，共44个子节点；另11题不拆分。19题每题都只spawn一次，且都由A创建；子节点sources全部为[A]，没有B→C这种子节点之间的后续依赖，也没有孙节点。实际执行串行，同阶段兄弟节点只能看到上一阶段的A归档，不能看到彼此本阶段新结果。最后F读取摘要统一回答，F不带环境工具。</p>',
        '<p>因此，本批结构是A→{B,C,…}→F或A→B→F；没有拆分的题为A→F（第22题在A超限，未进入F）。这些结果只能说明本次实际形成的结构表现，不能覆盖所有可能的general DAG拓扑。</p>',
        '<table><tr><th>题号</th><th>A做什么</th><th>子节点职责</th><th>形态</th></tr>'])
    for z in cases:
        n=int(z['case'][:2])
        if n in SPLITS:
            a,b,kind=SPLITS[n]
        else:a='A直接调查整道题';b='没有spawn；声明的完整子目标见下方原文';kind='A→F' if n!=22 else 'A达到32轮上限，未进入F'
        parts.append(f'<tr><td>{n:02d}</td><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(kind)}</td></tr>')
    parts.append('</table><h3>所有节点的原始assigned_scope、sources及实际声明子目标</h3>')
    for dec in decompositions:
        parts.append('<details><summary>第'+dec['case'][:2]+'题原始节点结构</summary><pre>'+html.escape(json.dumps(dec,ensure_ascii=False,indent=2))+'</pre></details>')
    parts.extend(['<h2>从轨迹能支持的弱点</h2>',
        '<p><b>共同弱点：</b>检索命中后不逐条验证合取条件和关系方向（2、6、11）；找到反证仍强行选最接近项（12、25）；当问题范围或证据不足时仍给确定选项（1、16、24、29）。共同计错7题说明错误并非都来自DAG的任务拆分。</p>',
        '<p><b>DAG：</b>子目标粒度不稳定，11题没有拆分而22题整题耗尽单节点预算；并列调查可能使用不同判据（13），或者只验证局部存在性而遗漏全局LoRA约束（24）；摘要中的否定和unresolved可以被finalizer覆盖或忽略（12、13、16）；完成检查只校验字段与布尔值，没有独立证明结论正确，最终汇总没有工具补查。73个摘要、29次finalizer以及128次check_subgoal带来额外调用，13个协议拒绝批次涉及20个请求动作、11道题。</p>',
        '<p><b>loop：</b>连续上下文有利于沿调用链追查和统一比较（13、20、22），但也会让早期解释反复自我强化（4、10）；会将参数记忆或假设版本凌驾于已看到的代码（14）；遇到多处同名实现时可能自行选一个“更canonical”的范围（29）。它缺少分支的独立复核，但也省去了节点切换、阶段检查与摘要综合成本。</p>',
        '<p><b>不能据此证明的结论：</b>19题拆分中13题正确、11题未拆分中6题正确，并不是随机分配，不能作为拆分提高准确率的因果证据。只有一种基础模型、关闭思考、一次正式采样，且节点串行；还有原始样本歧义与缺少直接实现的问题，当前结果不支持宣称两方法普遍等效或某种拓扑普遍更优。</p>',
        '<h2>评分与样本质量必须分开</h2><p>官方准确率仍为19/30对19/30。第1题存在多个可支持选项；第16题函数缺失；第12题标准答案的地图新颖性缺乏明确上下文支持；第24题A与D的适用性都需要复核；第25题当前代码已自动找空闲端口；第29题缺少测试范围限定。第17题虽然双方都命中标准，但DAG也记录.env/代理/路由实现不在context，依赖间接证据。这些情况限制了“答案正确＝完整代码推理正确”的解释。</p>',
        '<p>本次未修改prompt、预算、原始记录或评分，也没有新增模型调用。</p>'])
    (OUT/'report.html').write_text('\n'.join(parts),encoding='utf-8')
    index=ROOT/'index.html';s=index.read_text(encoding='utf-8')
    link='<p><a href="analysis/report.html">完整结果、逐题错误分析与DAG拆分</a></p>'
    if link not in s:s=s.replace('<h2>逐题结果',link+'<h2>逐题结果',1);index.write_text(s,encoding='utf-8')
    # Refresh the artifact inventory after adding the requested analysis.
    hashes={str(p.relative_to(ROOT)).replace('\\','/'):c.e.digest(p) for p in sorted(ROOT.rglob('*'))
            if p.is_file() and p.name!='artifact_hashes.json'}
    c.atomic(ROOT/'artifact_hashes.json',hashes)
    print(json.dumps({'report':str(OUT/'report.html'),'error_cases':len(ERRORS),'metrics':metrics},ensure_ascii=False))


if __name__=='__main__':main()
