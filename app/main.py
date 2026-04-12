from pathlib import Path
import json

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.models.schemas import AgentRunRecord, AgentTraceRecord, AskRequest, AskResponse
from app.services.container import build_container
from app.services.stock_tools import StockToolExecutor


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


@app.get("/api/runs/{run_id}", response_model=AgentRunRecord)
async def get_run(run_id: str) -> AgentRunRecord:
    record = container.agent_run_store.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return record


@app.post("/api/runs/{run_id}/resume")
async def resume_run(run_id: str) -> dict:
    try:
        resumed_run_id, response = await container.qa_service.resume_failed_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    resumed_record = container.agent_run_store.get_run(resumed_run_id)
    if resumed_record is None:
        raise HTTPException(status_code=500, detail="Resumed run was not persisted")
    return {
        "source_run_id": run_id,
        "resumed_run_id": resumed_run_id,
        "status": resumed_record.status,
        "symbol": response.symbol,
        "question": resumed_record.question,
    }


@app.post("/api/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict:
    result, record = container.agent_run_store.cancel_run(run_id)
    if result == "missing" or record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if result == "completed":
        raise HTTPException(status_code=409, detail="Completed runs cannot be cancelled")
    if result == "already_cancelled":
        return {"run_id": run_id, "status": "cancelled", "detail": "Run already cancelled"}
    return {
        "run_id": record.run_id,
        "status": record.status,
        "detail": "Run marked as cancelled. State-level cancellation does not terminate in-flight execution yet.",
    }


@app.get("/api/backtest/summary")
async def backtest_summary() -> dict:
    return container.backtest_service.summarize()


@app.post("/api/benchmark/run")
async def run_benchmark() -> dict:
    return await container.benchmark_service.run(
        lambda payload: container.qa_service.answer(
            payload,
            persist_side_effects=False,
            persist_trace=True,
            trace_memory_path=container.settings.benchmark_trace_path,
        )
    )


@app.get("/api/screener/demo")
async def screener_demo(
    limit: int = Query(default=3),
    max_pe: float = Query(default=30.0),
    min_revenue_growth: float = Query(default=5.0),
    require_positive_trend: bool = Query(default=True),
) -> dict:
    tools = StockToolExecutor(container.data_provider, container.knowledge_base)
    return json.loads(
        tools.screen_candidate_stocks(
            limit=limit,
            max_pe=max_pe,
            min_revenue_growth=min_revenue_growth,
            require_positive_trend=require_positive_trend,
        )
    )
