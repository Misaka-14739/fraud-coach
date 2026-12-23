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

## 1.1 版更新与验证

从旧版升级时，先按 Ctrl+C 停止服务。备份原项目后，解压更新包，把其中的文件与 static、docs 文件夹合并复制到 app.py 所在目录，覆盖同名文件。保留本地 .env 和 .venv，不需要重装依赖。重新运行 python app.py 并按 Ctrl+F5 刷新。同一个浏览器和地址下可读取旧记录。旧报告保留原分数，不补算新规则。

1. 复盘页用得分率绘制雷达图，列出长处、问题和替代话术。点击轮次查看员工原话和当时的客户回复。打印时展开全部记录，可在浏览器选保存为 PDF。练习等级按 90、70、60 分划分。
2. 每轮客户模型同时返回回答、候选结局和核查轮次。agents.py 检查阶段和证据轮次。成功与部分劝阻均需要至少两轮事实依据、解释和安排。客户犹豫或只说谢谢应继续沟通。明确离开、确认交接可单独结束。第 20 轮无其他结局则按上限结束。可提前手动提交。自动复盘会产生一次教练调用，失败可点重试评分。
3. 教练返回行为编号、证据轮次和简评。rubric.py 按固定分值去重、校验轮次并计算六维成绩。失当表达扣 5 分，之后修复加 3 分。取现题的流水查询只读取页面操作，每次练习最多加 5 分。结局不直接决定成绩。模型对行为的识别仍可能波动，不能用于正式考核。
4. 可切换平和、急躁、谨慎或随机性格。新增工程尾款常规交易，核查后合理办理可得分。离线版只有有限的性格分支，按关键词识别。新案例追加到 static/cases.json，还要在 rubric.FACTS 同步定义四个核查项。常规题索引为 6，另加常规题时需同步调整 agents.py 和 rubric.py 的判断。

![离线示例报告](docs/report.png)

## 代码和测试

- app.py 提供 GET /mode 以及 POST /agent。本地和 OpenAI 模式都需要本机 Python 服务。AI 模式每轮发送完整对话，不额外调用模型判断结局。
- static/app.js 管理练习状态和最近 20 条浏览器记录，static/report.js 生成报告。重新排序案例会影响旧记录的场景匹配。
- 在激活的环境运行 python -m unittest -v。测试使用模拟 HTTP 响应，无须真实密钥。实际 AI 验收可先直接断言被骗，再道歉修复，逐步核实，最后协商暂停和核实方案。检查报告是否引用两轮原话并分别计分。
- 离线验收可选平和性格的新户取现，查询流水，逐句输入「请问用途」「资金来源呢」「这和登记用途不符，有损失风险」「建议暂缓，请主管核实，可以吗」。应自动复盘。改为最后只说「我理解您」应继续。

仅供本地单人演示。公开前端包含练习线索，历史可修改，无账号、生产级审计或防作弊机制。开启 AI 会将模拟对话与相关练习内容发送至 OpenAI。只使用虚构数据，勿输入真实客户或银行内部信息。不要把开发服务暴露到公网。

## 放到 GitHub 前

确认实习单位对项目归属及公开展示的规定。只上传本目录中的可公开代码和虚构素材。不要上传原始案例、工作截图、客户信息、密钥、虚拟环境或 IDE 配置。README 可补充自己的设计取舍、测试结果与 AI 辅助范围。创建空仓库后，在独立解压的项目目录执行：

```bash
git init
git add .gitignore .env.example README.md requirements.txt agents.py app.py rubric.py test_app.py static docs
git diff --cached --name-only
```

确认列表中没有 .env 或敏感文件，再提交并将下方 URL 换成自己的仓库地址。

```bash
git commit -m "Build local fraud prevention role-play trainer"
git branch -M main
git remote add origin https://github.com/YOUR_NAME/fraud-coach.git
git push -u origin main
```
