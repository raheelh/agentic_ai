"""Central configuration, read once from the environment.

Every service imports `settings` from here rather than reading os.environ
directly, so defaults and validation live in exactly one place.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    savora_env: str = Field(default="local", alias="SAVORA_ENV")
    service_name: str = Field(default="savora-service", alias="SERVICE_NAME")

    # Data plane
    database_url: str = Field(
        default="postgresql+asyncpg://savora:savora@localhost:5432/savora",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    kafka_bootstrap_servers: str = Field(default="localhost:9092", alias="KAFKA_BOOTSTRAP_SERVERS")
    # MSK in staging/production is TLS-only (see infra/terraform/modules/msk);
    # local docker-compose Redpanda is PLAINTEXT.
    kafka_security_protocol: str = Field(default="PLAINTEXT", alias="KAFKA_SECURITY_PROTOCOL")

    # LLM
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    llm_model: str = Field(default="claude-sonnet-5", alias="SAVORA_LLM_MODEL")
    llm_max_tool_hops: int = Field(default=6, alias="SAVORA_LLM_MAX_TOOL_HOPS")

    # Inter-service URLs (used by the Orchestrator + gateway)
    orchestrator_url: str = Field(default="http://localhost:8001", alias="ORCHESTRATOR_URL")
    guest_experience_url: str = Field(default="http://localhost:8002", alias="GUEST_EXPERIENCE_URL")
    kitchen_ops_url: str = Field(default="http://localhost:8003", alias="KITCHEN_OPS_URL")
    pricing_promo_url: str = Field(default="http://localhost:8004", alias="PRICING_PROMO_URL")
    guest_care_url: str = Field(default="http://localhost:8005", alias="GUEST_CARE_URL")
    logistics_url: str = Field(default="http://localhost:8006", alias="LOGISTICS_URL")

    # Observability
    otel_exporter_otlp_endpoint: str = Field(
        default="http://localhost:4317", alias="OTEL_EXPORTER_OTLP_ENDPOINT"
    )

    # Guardrails (see savora_common.guardrails.policy)
    refund_auto_approve_ceiling_usd: float = Field(default=35.0, alias="SAVORA_REFUND_CEILING_USD")
    repeat_refund_lookback_days: int = Field(default=30, alias="SAVORA_REPEAT_REFUND_LOOKBACK_DAYS")
    repeat_refund_max_count: int = Field(default=2, alias="SAVORA_REPEAT_REFUND_MAX_COUNT")
    supplier_order_auto_limit_usd: float = Field(default=500.0, alias="SAVORA_SUPPLIER_ORDER_AUTO_LIMIT_USD")
    price_multiplier_min: float = Field(default=0.5, alias="SAVORA_PRICE_MULT_MIN")
    price_multiplier_max: float = Field(default=1.3, alias="SAVORA_PRICE_MULT_MAX")

    # Integrations
    slack_webhook_url: str = Field(default="", alias="SLACK_WEBHOOK_URL")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
