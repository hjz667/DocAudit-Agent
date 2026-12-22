# DocAudit Agent · 采购合同核对

正文里写“预付款 20%”，补充条款又改成“首付款 45%”。只检索“预付款”会漏掉第二处。打开网页点一次「开始核对」，就能看到初判如何被复核推翻。

![采购合同的两处证据和核对结果](demo.png)

## 本地运行

推荐 Python 3.11 或 3.12。Windows 可以双击 `start.cmd`，第一次运行会安装依赖。也可以在仓库根目录执行下面的命令。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8711
```

打开 http://127.0.0.1:8711 。macOS 和 Linux 把激活环境那一行换成 `source .venv/bin/activate`。

## 怎么查到冲突

[审计流程](audit.py) 用 LangGraph 串起检索、分析、校验和汇总四个角色，节点通过共享状态传递行号、证据、初判和复核结果。默认用确定性规则运行，方便直接追查每个数字。

1. 检索先找常用写法。分析按第一条证据给初判。
2. 校验扩大到“首付款”“保修期”等别名，统一月和年，再比较多处数值。
3. 结论不一致时走仲裁分支，重新读取对应条款。发现不同数字时保留两处证据，留给人判断采用哪一条。
4. 汇总输出可展开的证据和 JSON 报告。默认例子会标出第 3 行与第 10 行冲突，以及 6 个月质保低于 12 个月的内部要求。

[接口](app.py) 支持粘贴、TXT 和文字版 PDF。POST /jobs 返回任务编号，浏览器通过 GET /events/{id} 订阅 SSE 事件。两个工作线程处理任务，每个任务有自己的异步事件队列。结果只供单次订阅，未领取的任务十分钟后清理，重启服务会丢失。

## 目前的边界

这是可运行的采购条款演示，阈值是虚构的内部要求。规则只覆盖预付款、验收期和质保期。扫描 PDF 需要先做 OCR。中文大写数字、复杂表格、跨页引用和条款法律效力需要人工判断。文件上限 4 MB，解析后不超过 20 万字。适合在本机以单进程运行。

## 接入模型（可选）

默认不调用生成模型。勾选网页上的模型开关后，命中的证据会交给模型初审和写摘要，最终分项判定仍由规则核验。 远端服务会收到这些文本，演示请用样例。

在启动服务的同一个终端设置环境变量。Ollama 默认地址是 `http://127.0.0.1:11434/v1`，先用 `ollama list` 查看本机模型名，再将 `LLM_MODEL` 设为对应的名称。也可以用 DeepSeek、千问等兼容 Chat Completions 的服务。

```powershell
$env:LLM_BASE_URL = "https://api.deepseek.com"
$env:LLM_MODEL = "deepseek-chat"
# LLM_API_KEY 从本机环境读取，别写进仓库
python -m uvicorn app:app --host 127.0.0.1 --port 8711
```

接口实现见 [llm.py](llm.py)。下面的示例结果来自默认模式。
