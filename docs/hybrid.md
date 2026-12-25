# 守望 v1.5-B · 知识库混合检索

安装及配置见项目 README。

停止服务，备份本地 app.py、knowledge.py、static/knowledge.html 和 knowledge/index.sqlite3 到项目外。若有自行修改，先比较差异再合并。将增量包按原目录解压至 app.py 所在层。无需更换对话模型。运行 python -m unittest test_knowledge test_hybrid -v 验证，测试使用模拟向量。

先执行 python app.py 即可使用本地检索。普通查询、回车、快捷词和状态检查都不调用向量 API。向量按钮要在索引完整且 ENABLE_AI=true、已配置 OPENAI_API_KEY 时才可用。状态只反映配置和数据库记录，无法预判 API 权限或额度。

## 选择启用在线功能

先检查 knowledge/library、knowledge/public 和 knowledge/local 下所有子目录内的 Markdown、TXT、PDF，移出未授权内容、真实客户信息和内部材料。不要提交 .env 或知识索引。使用个人获准处理的公开资料、模拟数据和有效密钥。在线构建会向 OpenAI 发送全部片段的标题和正文，混合查询会发送本次查询，两者均可能计费。仅在允许外发时运行。

在项目根目录停止服务并依次运行

    python knowledge.py build --online
    python app.py

打开 http://127.0.0.1:8000/knowledge 并刷新。使用默认资料时预计显示向量 158 / 158。每次在线重建都重新处理全部资料。使用 text-embedding-3-small，512 维，每批最多 32 条。向量与片段保存在本机 SQLite。离线重建 python knowledge.py build 会替换向量索引，仅保留关键词功能。在线构建过程中若向量请求失败，旧索引保留。

## 对照练习

输入“有人让我把钱取出来交给开车来接的人，办完给我两百块”，先按回车记录前三条标题，再点混合检索。检查“兼职代收与现金交接”等材料是否更靠前。用“96110预警来电”检查精确词。排名属于检索线索，不代表交易风险概率。

现有算法将关键词分数按最高分归一化，占 45%，向量余弦相似度占 55%，低于 0.32 的相似度不贡献分数。这些权重尚未经真实语义评测校准。调用失败时可手动切换本地检索。
