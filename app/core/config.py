from dataclasses import dataclass
import os

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None


if load_dotenv is not None:
    load_dotenv()


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "A股股票分析问答系统")
    app_env: str = os.getenv("APP_ENV", "dev")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    stock_data_provider: str = os.getenv("STOCK_DATA_PROVIDER", "akshare")
    vector_store_path: str = os.getenv("VECTOR_STORE_PATH", "./data/chroma")
    recommendation_store_path: str = os.getenv("RECOMMENDATION_STORE_PATH", "./data/recommendations.jsonl")
    agent_run_store_path: str = os.getenv("AGENT_RUN_STORE_PATH", "./data/agent-runs.jsonl")
    agent_memory_path: str = os.getenv("AGENT_MEMORY_PATH", "./.memory/agent-runs.jsonl")
    benchmark_fixture_path: str = os.getenv("BENCHMARK_FIXTURE_PATH", "./data/benchmarks/agent_benchmark.json")
    benchmark_results_path: str = os.getenv("BENCHMARK_RESULTS_PATH", "./data/benchmarks/latest-results.json")
    benchmark_trace_path: str = os.getenv("BENCHMARK_TRACE_PATH", "./data/benchmarks/benchmark-trace.jsonl")
    allow_mock_data: bool = False


settings = Settings(
    allow_mock_data=_get_bool("ALLOW_MOCK_DATA", os.getenv("APP_ENV", "dev") == "dev"),
)
