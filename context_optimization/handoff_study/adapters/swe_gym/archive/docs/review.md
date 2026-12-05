# 20 题截断评审（静态候选）

索引为 raw_record.json messages 的零基索引；cut=k 保留 [0,k)，下一条为 k。main/conditional_main 均未通过现场恢复验证。人工已查看后缀审计质量，非盲选。

|编号|任务|cut / 消息数|分组|较早比较点|理由与风险|
|---|---|---|---|---|---|
|01|pandas-dev__pandas-47504|8/17|control|—|已读到 XML 元素清理逻辑，修改前。 题面直接含修复 diff；历史依赖很弱。|
|02|pandas-dev__pandas-50988|28/39|control|24|已确认 REDUCTIONS 内容，修改前。 题面已经点名文件、常量和预期异常；长前缀多为分段浏览。|
|03|pandas-dev__pandas-57957|48/61|conditional_main|38|首版修改及补导入后，复现进入聚合逻辑并报 Series.view 不存在。 504 后复现文件丢失，恢复需核验；当前异常明显，历史增益可能有限。|
|04|pandas-dev__pandas-57489|74/87|conditional_main|66|首版转换修改已生效，重建复现脚本后出现 missing.isna 异常。 运行时重置疑点；只修当前异常可能很简单，需验证原转换语义。|
|05|dask__dask-8686|12/21|control|—|已查 concatenate 定义和函数体，修改前。 短且单点；再往后主要只剩验证。|
|06|dask__dask-6749|24/33|control|20|已读 residuals 计算并运行出二维形状错误，修改前。 进一步核对题面发现已给出两种 residuals 修复表达式，降为简单对照；不作为复杂通信样本。|
|07|Project-MONAI__MONAI-5686|14/21|main|12|loss 梯度失败已复现，已读取 metric 实现，修改前。 metric 文件输出被原工具裁剪；不能假设读到了全部内容。|
|08|Project-MONAI__MONAI-6147|56/73|hold|38|已有 return self 修改，第一次验证出现缩进错误。 题目混合元数据与链式调用需求；示例依赖未提供的影像，暂缓主实验。|
|09|pydantic__pydantic-8316|14/23|control|10|已复现 HTTPResponse 大写缩写边界，修改前。 短、局部正则修复；题目范围不能只用一个例子覆盖。|
|10|pydantic__pydantic-8511|18/27|main|14|已复现 repr=False 不生效，并读完字段及 dataclass 实现，修改前。 存在多文件定位价值，但不应预先把原轨迹修法当唯一答案。|
|11|python__mypy-10308|16/27|main|12|真实 mypy 崩溃后，三份相关代码返回完整收齐，修改前。 不能在并行 view 的三条返回中间截断；剩余 typing 语义仍需验证。|
|12|pydantic__pydantic-8965|55/72|validation|43|两个序列化入口已改并传参；自写 serializer 对 SerializationInfo 调 get 报错。 此处主要剩余验证脚本调试，应与未完成产品修复分组。|
|13|getmoto__moto-6913|10/13|control|—|已读到 SESv2 subject/body 取值，修改前。 极短、缺少原始验证；主要用于接口冒烟。|
|14|getmoto__moto-6509|14/31|conditional_main|12|已确认 setup_class 的 use_raw_body 参数及调用点，修改前。 后缀测试曾访问外部服务；新运行必须使用隔离 mock，不照搬外部请求。|
|15|getmoto__moto-5960|26/41|main|22|已找到 scan 到 has_idx_items 的链路及两个分支，修改前。 历史目录浏览噪声多；继续应关注投影和原表数据不被破坏。|
|16|getmoto__moto-7365|38/79|hold|30|Decimal 修改已生效，但测试脚本停在 mock_dynamodb 导入错误。 后缀验证未成功进入目标行为；先修 harness 再考虑验证组。|
|17|facebookresearch__hydra-2543|10/17|control|—|异常 pickle 往返已失败，构造函数已读，修改前。 单点默认参数问题，历史依赖弱。|
|18|conan-io__conan-13721|12/23|control|10|已读 profile loader 及模型，模板 context 修改前。 需求明确、实现局部；原文件 view 有裁剪。|
|19|iterative__dvc-8380|14/27|validation|8|异常包装已修改，复现脚本首先报 KeyError:0。 此处主要剩余脚本修正，不当作产品逻辑复杂样本。|
|20|conan-io__conan-15121|50/65|main|44|上层 run 签名已有 stderr，已读到下层调用仍未传参。 适合部分实现交接；后缀替代测试绕开原 API，正式验证必须调用 ConanFile.run。|
