from dataclasses import dataclass

from app.core.config import Settings, settings
from app.services.backtest_service import BacktestService
from app.services.benchmark_service import BenchmarkService
from app.services.agent_executor import AgentExecutor
from app.services.agent_evaluator import AgentEvaluator
from app.services.agent_memory import AgentMemoryService
from app.services.agent_planner import AgentPlanner
from app.services.agent_run_store import AgentRunStore
from app.services.agent_runner import AgentRunner
from app.services.data_provider import AkshareStockDataProvider
from app.services.evaluation import EvaluationService
from app.services.knowledge_base import KnowledgeBaseService
from app.services.qa_service import StockQAService
from app.services.recommendation_store import RecommendationStoreService


@dataclass
class AppContainer:
    settings: Settings
    qa_service: StockQAService
    agent_memory: AgentMemoryService
    backtest_service: BacktestService
    benchmark_service: BenchmarkService
    data_provider: AkshareStockDataProvider
    knowledge_base: KnowledgeBaseService
    agent_run_store: AgentRunStore


def build_container() -> AppContainer:
    if settings.stock_data_provider != "akshare":
        raise RuntimeError(f"Unsupported stock data provider: {settings.stock_data_provider}")

    data_provider = AkshareStockDataProvider(allow_mock_data=settings.allow_mock_data)
    knowledge_base = KnowledgeBaseService(settings.vector_store_path)
    agent_planner = AgentPlanner()
    agent_evaluator = AgentEvaluator()
    agent_runner = AgentRunner(data_provider, knowledge_base, agent_planner, agent_evaluator)
    agent_executor = AgentExecutor(agent_runner, data_provider, knowledge_base, agent_evaluator)
    evaluation_service = EvaluationService()
    recommendation_store = RecommendationStoreService(settings.recommendation_store_path)
    agent_run_store = AgentRunStore(settings.agent_run_store_path)
    agent_memory = AgentMemoryService(settings.agent_memory_path)
    backtest_service = BacktestService(settings.recommendation_store_path, data_provider)
    benchmark_service = BenchmarkService(
        settings.benchmark_fixture_path,
        settings.benchmark_results_path,
        settings.benchmark_trace_path,
        agent_run_store,
    )
    qa_service = StockQAService(settings, data_provider, knowledge_base, evaluation_service, recommendation_store, agent_executor, agent_run_store, agent_memory, agent_planner)
    return AppContainer(
        settings=settings,
        qa_service=qa_service,
        agent_memory=agent_memory,
        backtest_service=backtest_service,
        benchmark_service=benchmark_service,
        data_provider=data_provider,
        knowledge_base=knowledge_base,
        agent_run_store=agent_run_store,
    )
