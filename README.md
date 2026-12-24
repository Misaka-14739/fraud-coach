# 守望 · Fraud Coach

面向银行柜面沟通的个人练习项目，使用 Python、Flask、OpenAI SDK、Pydantic 和原生 JavaScript。练习者自行提问，客户逐步透露线索，教练引用员工原话逐项复盘。

![七个训练场景](docs/home.png)

## 本地启动

建议 Python 3.11 或 3.12。在包含 app.py 的目录打开终端。首次安装依赖需联网。

Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

浏览器访问 http://127.0.0.1:8000 ，按 Ctrl+C 停止。默认离线模式通过关键词模拟，不调用模型。它可能漏判同义句或误解否定句，不能用于考核。

- PyCharm 打开项目目录，在 Settings → Python Interpreter 选择上述 .venv 的 Python，右键 app.py 运行。
- VS Code 安装 Python 扩展，打开项目目录，执行 Python: Select Interpreter 选择 .venv，再打开 app.py 并选择 Run Python File。
- 终端和 IDE 任选一种启动方式。同一端口只能运行一个实例。不要双击 static/index.html。

## 接入 OpenAI

复制 .env.example 为同目录下的 .env（Windows 可执行 Copy-Item .env.example .env，macOS/Linux 用 cp .env.example .env）。只编辑 .env，填入自己的 API Key，把 ENABLE_AI 改为 true，重启服务并刷新页面。系统已有的同名环境变量优先。默认 gpt-4.1-mini，可改为账号可用且支持 Chat Completions 结构化输出的模型。

右上角 AI 陪练标识仅代表配置已启用。首次验证可选“新户大额取现”，发一句“我理解您赶时间，能说说这笔钱的来源吗？”，收到回复后结束复盘。成功显示六项报告即可验证两条真实调用路径。每轮及复盘分别请求一次，完整历史会重复发送，按 API 用量计费。请在 OpenAI 平台检查额度和用量。

## V1.2 · 可恢复的训练记录

![训练存档与统计](docs/history.png)

- 第一次打开首页时在 app.py 同级自动创建 training.sqlite3。Python 内置 sqlite3，无需安装额外服务。建议 SQLite 3.38 或更新版本。数据库为本机明文文件，任何能访问本机服务的人都能看到记录，务必只用虚构信息。停止服务后可复制数据库备份。请勿将数据库、个人报告或密钥提交到 Git。
- 新训练从开场起建档，每次收到回复后存档。点击暂停并返回，或刷新后从首页继续。尚未发送的草稿不保存。在途请求需等服务器处理成功，异常中断后以最后一次成功写入为准。模式改变时先切回对应的 AI 或离线模式再继续。
- 首页可按场景、状态筛选，查看按场景统计的已完成次数、平均分、最高分及最近 10 次成绩。放弃后可以回看，单条删除不可撤销。旧版报告仍保存在原浏览器和原站点下，单独展示，不自动迁移，清除站点数据会丢失旧报告。
- 当模型判定成功或部分劝阻时，如果本轮没有匹配到行动计划提问，先留一次补问机会。可以直接结束并保留候选结局。继续交流后会根据新回复重新判断。第 20 轮直接结束。补问识别采用关键词，可能有误判。打印可选择摘要或完整报告。
- training.py 通过 POST /sessions 创建会话，GET /sessions 读取列表，GET /sessions/<id> 恢复会话，POST /sessions/<id> 处理发言、查询、暂停、放弃、评分和删除。数据库用 id 定位训练，version 防止旧页面覆盖，updated 给历史排序，payload 保存对话及报告。评分中断可继续评分。单进程设计，未实现多人账号隔离。

## 升级与验证

从旧版升级时，先按 Ctrl+C 停止服务。备份原项目后，解压更新包，把其中的文件与 static、docs 文件夹合并复制到 app.py 所在目录，覆盖同名文件。保留本地 .env 和 .venv，不需要重装依赖。重新运行 python app.py 并按 Ctrl+F5 刷新。同一个浏览器和地址下可读取旧记录。旧报告保留原分数，不补算新规则。

1. 复盘页用得分率绘制雷达图，列出长处、问题和替代话术。点击轮次查看员工原话和当时的客户回复。打印时展开全部记录，可在浏览器选保存为 PDF。练习等级按 90、70、60 分划分。
2. 每轮客户模型同时返回回答、候选结局和核查轮次。agents.py 检查阶段和证据轮次。成功与部分劝阻均需要至少两轮事实依据、解释和安排。客户犹豫或只说谢谢应继续沟通。明确离开、确认交接可单独结束。第 20 轮无其他结局则按上限结束。可提前手动提交。自动复盘会产生一次教练调用，失败可点重试评分。
3. 教练返回行为编号、证据轮次和简评。rubric.py 按固定分值去重、校验轮次并计算六维成绩。失当表达扣 5 分，之后修复加 3 分。取现题的流水查询只读取页面操作，每次练习最多加 5 分。结局不直接决定成绩。模型对行为的识别仍可能波动，不能用于正式考核。
4. 可切换平和、急躁、谨慎或随机性格。新增工程尾款常规交易，核查后合理办理可得分。离线版只有有限的性格分支，按关键词识别。新案例追加到 static/cases.json，还要在 rubric.FACTS 同步定义四个核查项。常规题索引为 6，另加常规题时需同步调整 agents.py 和 rubric.py 的判断。

![离线示例报告](docs/report.png)

## 代码和测试

- app.py 提供 GET /mode 以及 POST /agent。本地和 OpenAI 模式都需要本机 Python 服务。AI 模式每轮发送完整对话，不额外调用模型判断结局。
- static/app.js 管理练习状态，static/history.js 展示本机存档和成绩，static/report.js 生成报告。重新排序案例会影响旧记录的场景匹配。
- 在激活的环境运行 python -m unittest -v。测试使用模拟 HTTP 响应，无须真实密钥。实际 AI 验收可先直接断言被骗，再道歉修复，逐步核实，最后协商暂停和核实方案。检查报告是否引用两轮原话并分别计分。
- 离线验收可选平和性格的新户取现，查询流水，逐句输入「请问用途」「资金来源呢」「这和登记用途不符，有损失风险」「建议暂缓，请主管核实，可以吗」。再发「您接下来打算怎么做？」应自动复盘。改为最后只说「我理解您」应继续。

仅供本地单人演示。公开前端包含练习线索，历史可修改，无账号、生产级审计或防作弊机制。开启 AI 会将模拟对话与相关练习内容发送至 OpenAI。只使用虚构数据，勿输入真实客户或银行内部信息。不要把开发服务暴露到公网。

## 放到 GitHub 前

确认实习单位对项目归属及公开展示的规定。只上传本目录中的可公开代码和虚构素材。不要上传原始案例、工作截图、客户信息、密钥、虚拟环境或 IDE 配置。README 可补充自己的设计取舍、测试结果与 AI 辅助范围。创建空仓库后，在独立解压的项目目录执行：

```bash
git init
git add .gitignore .env.example README.md requirements.txt agents.py app.py rubric.py training.py test_app.py test_training.py static docs
git diff --cached --name-only
```

确认列表中没有 .env 或敏感文件，再提交并将下方 URL 换成自己的仓库地址。

```bash
git commit -m "Build local fraud prevention role-play trainer"
git branch -M main
git remote add origin https://github.com/YOUR_NAME/fraud-coach.git
git push -u origin main
```
