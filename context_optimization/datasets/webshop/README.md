# WebShop · 本地10k商品环境

本次使用10,000件商品、随机种子233，固定30道原始购物指令。样本选择见[selection.json](selection.json)，完整商品数据和索引仍保留在`_local/webshop/datasets/products_10k_20261223/`，不重复纳入结果归档。这不是官方500题测试集。

[数据哈希](dataset_manifest.json) · [环境固定版本](server_source_manifest.json) · [实验结果](../../experiments/webshop/README.md)

可运行环境客户端在[environment.py](environment.py)，原作者服务源码在[server/](server/)，85个原文件逐字迁移，配置在[runtime_config/utils.py](runtime_config/utils.py)。运行和创建服务的命令见[HOW_TO_RUN](../../experiments/webshop/HOW_TO_RUN.md)，原作者版本与迁移哈希见[runtime_manifest.json](runtime_manifest.json)。

新运行将同组商品数据`data/`与索引`search_engine/`放在本目录忽略的`runtime_data/`；服务及方法代码均从仓库读取，不依赖旧`_local`代码。
