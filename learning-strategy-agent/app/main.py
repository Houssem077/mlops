from typing import Dict

from fastapi import FastAPI, HTTPException

from app.config import AgentConfig
from app.database import PredictionHistoryRepository
from app.drift_analyzer import DriftAnalyzer
from app.error_analyzer import ErrorAnalyzer
from app.metrics_collector import MetricsCollector
from app.schemas import AnalyzeStrategyRequest, LearningStrategyResult
from app.strategy_decider import StrategyDecider
from app.retrain_client import trigger_retraining

import traceback
from dotenv import load_dotenv

load_dotenv()
config = AgentConfig.from_env()

repository = PredictionHistoryRepository(config)
metrics_collector = MetricsCollector()
error_analyzer = ErrorAnalyzer(config)
drift_analyzer = DriftAnalyzer(config)
strategy_decider = StrategyDecider(config)


app = FastAPI(
    title="Learning Strategy Agent",
    description=(
        "Agent responsible for deciding whether the ML model should be "
        "retrained, audited, tuned, or kept unchanged."
    ),
    version="1.0.0",
)


@app.get("/health")
def health() -> Dict[str, object]:
    return {
        "status": "ok",
        "agent": "learning-strategy-agent",
        "postgres_host": config.postgres_host,
        "postgres_db": config.postgres_db,
        "postgres_schema": config.postgres_schema,
        "history_table": config.history_table,
        "model_version_filter": config.model_version_filter,
    }


@app.post("/strategy/analyze", response_model=LearningStrategyResult)
def analyze_strategy(
    request: AnalyzeStrategyRequest,
) -> LearningStrategyResult:
    try:
        history_dataframe = repository.fetch_prediction_history(
            max_rows=request.max_rows,
            model_version=request.model_version,
        )

        metrics = metrics_collector.collect(history_dataframe)
        error_analysis = error_analyzer.analyze(history_dataframe)
        drift_analysis = drift_analyzer.analyze(history_dataframe)

        result = strategy_decider.decide(
            metrics=metrics,
            error_analysis=error_analysis,
            drift_analysis=drift_analysis,
        )

        retrain_trigger_result = trigger_retraining(
            result=result,
            config=config,
            max_rows=request.max_rows,
        )

        result.retrain_trigger_result = retrain_trigger_result

        return result

    except Exception as exc:
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail={
                "error_type": exc.__class__.__name__,
                "error_repr": repr(exc),
            },
        ) from exc

@app.get("/debug/db")
def debug_database():
    try:
        with repository._get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SHOW server_encoding;")
                server_encoding = cursor.fetchone()[0]

                cursor.execute("SHOW client_encoding;")
                client_encoding = cursor.fetchone()[0]

                cursor.execute("SHOW lc_messages;")
                lc_messages = cursor.fetchone()[0]

                cursor.execute("SELECT current_database();")
                database = cursor.fetchone()[0]

                cursor.execute("SELECT current_user;")
                user = cursor.fetchone()[0]

                cursor.execute(
                    "SELECT to_regclass('learning_strategy.prediction_history');"
                )
                table_exists = cursor.fetchone()[0]

        return {
            "status": "ok",
            "database": database,
            "user": user,
            "server_encoding": server_encoding,
            "client_encoding": client_encoding,
            "lc_messages": lc_messages,
            "table_exists": table_exists,
        }

    except Exception as exc:
        traceback.print_exc()
        return {
            "status": "error",
            "error_type": exc.__class__.__name__,
            "error_repr": repr(exc),
        }        