from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.models.schemas import AgentTraceRecord, AskRequest, AskResponse
from app.services.container import build_container


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="A股股票分析问答系统", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

container = build_container()


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"app_name": container.settings.app_name},
    )


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "provider": container.settings.stock_data_provider}


@app.post("/api/ask", response_model=AskResponse)
async def ask(payload: AskRequest) -> AskResponse:
    try:
        return await container.qa_service.answer(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/trace/latest", response_model=AgentTraceRecord)
async def latest_trace(symbol: str = Query(...), question: str | None = Query(default=None)) -> AgentTraceRecord:
    record = container.agent_memory.get_latest(symbol=symbol, question=question)
    if record is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return record
