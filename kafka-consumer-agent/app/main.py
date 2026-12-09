import json
import logging
import os
import time
from typing import Any, Dict

import requests
from confluent_kafka import Consumer, KafkaError, KafkaException


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

logger = logging.getLogger("kafka-consumer-agent")


KAFKA_BOOTSTRAP_SERVERS = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS",
    "192.168.56.12:9092",
)

KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "error-logs")

KAFKA_GROUP_ID = os.getenv(
    "KAFKA_GROUP_ID",
    "kafka-to-data-drift-agent",
)

DATA_DRIFT_URL = os.getenv(
    "DATA_DRIFT_URL",
    "http://data-drift-agent:8005/agent/analyze/kafka",
)

WORKER_ENRICHER_BASE_URL = os.getenv(
    "WORKER_ENRICHER_BASE_URL",
    "http://192.168.56.11:8020",
).rstrip("/")

WORKER_ENRICHER_URL_MAP_JSON = os.getenv(
    "WORKER_ENRICHER_URL_MAP_JSON",
    "{}",
)

ENRICHMENT_ENABLED = os.getenv(
    "ENRICHMENT_ENABLED",
    "true",
).strip().lower() in {"true", "1", "yes", "y"}

ENRICHMENT_REQUIRED = os.getenv(
    "ENRICHMENT_REQUIRED",
    "false",
).strip().lower() in {"true", "1", "yes", "y"}

HTTP_TIMEOUT_SECONDS = int(os.getenv("HTTP_TIMEOUT_SECONDS", "30"))

AUTO_OFFSET_RESET = os.getenv("KAFKA_AUTO_OFFSET_RESET", "latest")


def parse_kafka_message(raw_value: bytes | None) -> Dict[str, Any]:
    if raw_value is None:
        return {"message": ""}

    text = raw_value.decode("utf-8", errors="replace")

    try:
        parsed = json.loads(text)

        if isinstance(parsed, dict):
            return parsed

        return {"message": str(parsed)}

    except json.JSONDecodeError:
        return {"message": text}


def get_worker_id(event: Dict[str, Any]) -> str:
    worker_id = event.get("worker_id")

    if worker_id:
        return str(worker_id)

    source = event.get("source")

    if source:
        return str(source)

    host = event.get("host")

    if isinstance(host, dict) and host.get("name"):
        return str(host.get("name"))

    return "worker"


def get_worker_enricher_url(event: Dict[str, Any]) -> str:
    worker_id = get_worker_id(event)

    try:
        mapping = json.loads(WORKER_ENRICHER_URL_MAP_JSON)

        if isinstance(mapping, dict) and worker_id in mapping:
            return str(mapping[worker_id]).rstrip("/")

    except Exception:
        pass

    return WORKER_ENRICHER_BASE_URL


def enrich_event(event: Dict[str, Any]) -> Dict[str, Any]:
    if not ENRICHMENT_ENABLED:
        return event

    enricher_base_url = get_worker_enricher_url(event)
    url = f"{enricher_base_url}/enrich"

    try:
        response = requests.post(
            url,
            json={"event": event},
            timeout=HTTP_TIMEOUT_SECONDS,
        )

        response_body = response.json() if response.content else {}

        if response.ok:
            enriched_event = response_body.get("event")

            if isinstance(enriched_event, dict):
                logger.info(
                    "Event enriched successfully worker_id=%s service_name=%s",
                    enriched_event.get("worker_id"),
                    enriched_event.get("service_name"),
                )

                return enriched_event

            logger.warning(
                "Worker Enricher returned success but no event field. url=%s response=%s",
                url,
                response_body,
            )

            return event

        logger.error(
            "Worker Enricher returned failure status_code=%s response=%s",
            response.status_code,
            response_body,
        )

        if ENRICHMENT_REQUIRED:
            raise RuntimeError(f"Worker Enricher failed with status_code={response.status_code}")

        fallback_event = dict(event)
        fallback_event["enrichment_status"] = "FAILED"
        fallback_event["enrichment_error"] = response_body

        return fallback_event

    except Exception as exc:
        logger.exception("Worker Enricher call failed url=%s", url)

        if ENRICHMENT_REQUIRED:
            raise

        fallback_event = dict(event)
        fallback_event["enrichment_status"] = "FAILED"
        fallback_event["enrichment_error"] = repr(exc)

        return fallback_event


def send_to_data_drift(event: Dict[str, Any]) -> Dict[str, Any]:
    response = requests.post(
        DATA_DRIFT_URL,
        json=event,
        timeout=HTTP_TIMEOUT_SECONDS,
    )

    try:
        response_body = response.json() if response.content else None
    except Exception:
        response_body = response.text

    return {
        "success": response.ok,
        "status_code": response.status_code,
        "response": response_body,
    }


def create_consumer() -> Consumer:
    return Consumer(
        {
            "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
            "group.id": KAFKA_GROUP_ID,
            "auto.offset.reset": AUTO_OFFSET_RESET,
            "enable.auto.commit": False,
        }
    )


def run() -> None:
    logger.info("Kafka Consumer Agent starting")
    logger.info("Kafka bootstrap servers: %s", KAFKA_BOOTSTRAP_SERVERS)
    logger.info("Kafka topic: %s", KAFKA_TOPIC)
    logger.info("Kafka group id: %s", KAFKA_GROUP_ID)
    logger.info("Data Drift URL: %s", DATA_DRIFT_URL)
    logger.info("Worker Enricher URL: %s", WORKER_ENRICHER_BASE_URL)
    logger.info("Enrichment enabled: %s", ENRICHMENT_ENABLED)
    logger.info("Enrichment required: %s", ENRICHMENT_REQUIRED)
    logger.info("Auto offset reset: %s", AUTO_OFFSET_RESET)

    while True:
        consumer = None

        try:
            consumer = create_consumer()
            consumer.subscribe([KAFKA_TOPIC])

            logger.info("Kafka consumer connected and subscribed successfully")

            while True:
                message = consumer.poll(timeout=1.0)

                if message is None:
                    continue

                if message.error():
                    if message.error().code() == KafkaError._PARTITION_EOF:
                        continue

                    raise KafkaException(message.error())

                raw_event = parse_kafka_message(message.value())

                container_name = None
                container = raw_event.get("container")

                if isinstance(container, dict):
                    container_name = container.get("name")

                logger.info(
                    "Received Kafka message topic=%s partition=%s offset=%s container=%s",
                    message.topic(),
                    message.partition(),
                    message.offset(),
                    container_name,
                )

                enriched_event = enrich_event(raw_event)

                logger.info(
                    "Sending enriched event to Data Drift service_name=%s cpu=%s ram=%s storage=%s",
                    enriched_event.get("service_name"),
                    enriched_event.get("cpu_usage"),
                    enriched_event.get("ram_usage"),
                    enriched_event.get("storage_usage"),
                )

                result = send_to_data_drift(enriched_event)

                if result["success"]:
                    consumer.commit(message=message)

                    logger.info(
                        "Posted enriched Kafka message to Data Drift successfully status_code=%s",
                        result["status_code"],
                    )
                else:
                    logger.error(
                        "Data Drift returned failure status_code=%s response=%s",
                        result["status_code"],
                        result["response"],
                    )

                    time.sleep(5)

        except Exception:
            logger.exception("Kafka Consumer Agent crashed, retrying in 5 seconds")
            time.sleep(5)

        finally:
            if consumer is not None:
                consumer.close()


if __name__ == "__main__":
    run()