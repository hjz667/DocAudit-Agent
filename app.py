import asyncio, io, json, secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pypdf import PdfReader
from audit import graph

app = FastAPI()
workers = ThreadPoolExecutor(max_workers=2)
jobs = {}


def parse(data, pdf):
    pages = (
        [data.decode("utf-8-sig")]
        if not pdf
        else [p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages]
    )
    rows = [
        dict(page=i, line=j, text=line.strip())
        for i, p in enumerate(pages, 1)
        for j, line in enumerate(p.splitlines(), 1)
        if line.strip()
    ]
    if not rows or sum(len(r["text"]) for r in rows) > 200000:
        raise ValueError("需要可复制文字，最多 20 万字")
    return rows


def run(data, pdf, llm, emit):
    try:
        rows = parse(data, pdf)
        for step in graph.stream(dict(lines=rows, llm=llm), stream_mode="updates"):
            name, update = next(iter(step.items()))
            event = dict(stage=name)
            if name == "retrieve":
                event["count"] = sum(map(len, update["evidence"].values()))
            if name == "verify":
                event["conflicts"] = update["conflicts"]
            if name == "summarize":
                event.update(update)
            emit(event)
    except Exception:
        emit(
            dict(stage="error", message="请检查文本编码、PDF 文字层、长度或模型配置。")
        )
    finally:
        emit(None)


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/jobs")
async def submit(
    text: str = Form(""), file: UploadFile | None = File(None), llm: bool = Form(False)
):
    data = await file.read(4000001) if file else text.encode()
    if not data or len(data) > 4000000:
        raise HTTPException(400, "请提供 4 MB 以内的文本或 PDF")
    if len(jobs) >= 24:
        raise HTTPException(429, "队列已满，请稍后重试")
    key = secrets.token_hex(16)
    loop = asyncio.get_running_loop()
    queue = jobs[key] = asyncio.Queue()
    loop.call_later(600, jobs.pop, key, None)
    loop.run_in_executor(
        workers,
        run,
        data,
        data.startswith(b"%PDF"),
        llm,
        lambda evt: loop.call_soon_threadsafe(queue.put_nowait, evt),
    )
    return {"id": key}


@app.get("/events/{key}")
async def events(key: str):
    queue = jobs.pop(key, None)
    if queue is None:
        raise HTTPException(404, "任务过期或已订阅")

    async def stream():
        while True:
            event = await queue.get()
            if event is None:
                break
            yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )
