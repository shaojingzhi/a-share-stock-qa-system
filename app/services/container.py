from dataclasses import dataclass

from app.core.config import Settings, settings
from app.services.agent_memory import AgentMemoryService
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


def build_container() -> AppContainer:
    if settings.stock_data_provider != "akshare":
        raise RuntimeError(f"Unsupported stock data provider: {settings.stock_data_provider}")

    data_provider = AkshareStockDataProvider(allow_mock_data=settings.allow_mock_data)
    knowledge_base = KnowledgeBaseService(settings.vector_store_path)
    agent_runner = AgentRunner(data_provider, knowledge_base)
    evaluation_service = EvaluationService()
    recommendation_store = RecommendationStoreService(settings.recommendation_store_path)
    agent_memory = AgentMemoryService(settings.agent_memory_path)
    qa_service = StockQAService(settings, data_provider, knowledge_base, evaluation_service, recommendation_store, agent_runner, agent_memory)
    return AppContainer(settings=settings, qa_service=qa_service, agent_memory=agent_memory)
