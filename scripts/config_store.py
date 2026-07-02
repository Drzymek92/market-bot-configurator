"""DynamoDB-backed per-market config store (D11).

Single-table design:
    PK  = MARKET#<locale>
    SK  = CONFIG#<version>            (a market config)
        | PROMPT#<intent>#<variant>   (a prompt record)
    GSI `by_language_group`: gsi1pk = LANG#<group>, gsi1sk = MARKET#<locale>
        → "give me every market in the Slavic group" without a scan.

The full read/write path is exercised: put_item, get_item, query (+ begins_with), GSI query,
scan + FilterExpression, update_item, and PartiQL execute_statement. Configs are stored with a
JSON `body` plus flat scalar attributes (locale/language/language_group/version/status) for
indexing and filtering — this sidesteps DynamoDB's nested-map + Decimal handling entirely.

Offline-testable (D15): pass a moto-mocked boto3 resource/client, or run inside `moto.mock_aws()`.
"""
from __future__ import annotations

import json
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr, Key
from boto3.dynamodb.types import TypeDeserializer

from config.settings import AWS_REGION, DDB_TABLE, GSI_NAME
from scripts.logger import get_logger
from scripts.models import MarketConfig, PromptRecord

logger = get_logger("config_store")

_DESERIALIZER = TypeDeserializer()


class ConfigStore:
    """Read/write access to the per-market bot-config table."""

    def __init__(
        self,
        table_name: str = DDB_TABLE,
        region: str = AWS_REGION,
        *,
        resource: Any = None,
        client: Any = None,
    ) -> None:
        self.table_name = table_name
        self.region = region
        self._resource = resource or boto3.resource("dynamodb", region_name=region)
        self._client = client or boto3.client("dynamodb", region_name=region)
        self._table = self._resource.Table(table_name)

    # --- key helpers ------------------------------------------------------------
    @staticmethod
    def _config_pk(locale: str) -> str:
        return f"MARKET#{locale}"

    @staticmethod
    def _config_sk(version: str) -> str:
        return f"CONFIG#{version}"

    @staticmethod
    def _prompt_sk(intent: str, variant: str) -> str:
        return f"PROMPT#{intent}#{variant}"

    @staticmethod
    def _gsi_pk(group: str) -> str:
        return f"LANG#{group}"

    # --- schema (test/local; real infra should be provisioned via IaC) ----------
    def create_table(self) -> None:
        """Create the table + GSI. For tests and local dev; not the production provisioning path."""
        self._resource.create_table(
            TableName=self.table_name,
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
                {"AttributeName": "gsi1pk", "AttributeType": "S"},
                {"AttributeName": "gsi1sk", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": GSI_NAME,
                    "KeySchema": [
                        {"AttributeName": "gsi1pk", "KeyType": "HASH"},
                        {"AttributeName": "gsi1sk", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        self._table.wait_until_exists()
        logger.info("created table %s (GSI %s)", self.table_name, GSI_NAME)

    # --- writes -----------------------------------------------------------------
    def put_config(self, cfg: MarketConfig) -> None:
        """Upsert a market config (put_item)."""
        item = {
            "pk": self._config_pk(cfg.locale),
            "sk": self._config_sk(cfg.version),
            "gsi1pk": self._gsi_pk(cfg.language_group),
            "gsi1sk": self._config_pk(cfg.locale),
            "locale": cfg.locale,
            "language": cfg.language,
            "language_group": cfg.language_group,
            "version": cfg.version,
            "status": cfg.status,
            "body": cfg.model_dump_json(),
        }
        self._table.put_item(Item=item)
        logger.info("put config %s@%s (%s)", cfg.locale, cfg.version, cfg.status)

    def put_prompt(self, locale: str, prompt: PromptRecord) -> None:
        """Upsert a prompt record under a market (put_item)."""
        self._table.put_item(
            Item={
                "pk": self._config_pk(locale),
                "sk": self._prompt_sk(prompt.intent, prompt.variant),
                "intent": prompt.intent,
                "variant": prompt.variant,
                "body": prompt.model_dump_json(),
            }
        )
        logger.info("put prompt %s/%s@%s", locale, prompt.intent, prompt.variant)

    def update_status(self, locale: str, version: str, status: str) -> None:
        """Promote/retire a config version (update_item on a single attribute)."""
        if status not in {"draft", "active"}:
            raise ValueError(f"status must be 'draft' or 'active', got {status!r}")
        self._table.update_item(
            Key={"pk": self._config_pk(locale), "sk": self._config_sk(version)},
            UpdateExpression="SET #s = :s",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": status},
            ConditionExpression=Attr("pk").exists(),  # fail if the config doesn't exist
        )
        logger.info("update status %s@%s -> %s", locale, version, status)

    # --- reads ------------------------------------------------------------------
    @staticmethod
    def _item_to_config(item: dict[str, Any]) -> MarketConfig:
        """Parse the JSON body and overlay the mutable flat `status` attribute.

        `status` is stored as a top-level attribute (not just inside `body`) so it can be flipped
        with a cheap update_item; reads treat that attribute as authoritative for status.
        """
        cfg = MarketConfig.model_validate_json(item["body"])
        if "status" in item:
            cfg = cfg.model_copy(update={"status": item["status"]})
        return cfg

    def get_config(self, locale: str, version: str = "v1") -> MarketConfig | None:
        """Fetch one config version (get_item). None if absent."""
        resp = self._table.get_item(
            Key={"pk": self._config_pk(locale), "sk": self._config_sk(version)}
        )
        item = resp.get("Item")
        return self._item_to_config(item) if item else None

    def list_config_versions(self, locale: str) -> list[MarketConfig]:
        """All config versions for a market (query + begins_with on the sort key)."""
        resp = self._table.query(
            KeyConditionExpression=Key("pk").eq(self._config_pk(locale))
            & Key("sk").begins_with("CONFIG#")
        )
        return [self._item_to_config(i) for i in resp.get("Items", [])]

    def query_by_language_group(self, group: str) -> list[MarketConfig]:
        """Every market config in a language group (GSI query — no scan)."""
        resp = self._table.query(
            IndexName=GSI_NAME,
            KeyConditionExpression=Key("gsi1pk").eq(self._gsi_pk(group)),
        )
        return [self._item_to_config(i) for i in resp.get("Items", [])]

    def scan_by_language(self, language: str) -> list[MarketConfig]:
        """All configs for an ISO language code (scan + FilterExpression).

        Scans are O(table) — used here only to demonstrate the access path; prefer the GSI in
        production.
        """
        resp = self._table.scan(FilterExpression=Attr("language").eq(language))
        return [
            self._item_to_config(i)
            for i in resp.get("Items", [])
            if "body" in i and i.get("sk", "").startswith("CONFIG#")
        ]

    def partiql_versions(self, locale: str) -> list[MarketConfig]:
        """All config versions for a market via PartiQL (execute_statement)."""
        resp = self._client.execute_statement(
            Statement=f'SELECT * FROM "{self.table_name}" WHERE pk = ?',
            Parameters=[{"S": self._config_pk(locale)}],
        )
        out: list[MarketConfig] = []
        for raw in resp.get("Items", []):
            item = {k: _DESERIALIZER.deserialize(v) for k, v in raw.items()}
            if item.get("sk", "").startswith("CONFIG#") and "body" in item:
                out.append(self._item_to_config(item))
        return out

    def get_prompt(self, locale: str, intent: str, variant: str = "v1") -> PromptRecord | None:
        """Fetch one prompt record (get_item). None if absent."""
        resp = self._table.get_item(
            Key={"pk": self._config_pk(locale), "sk": self._prompt_sk(intent, variant)}
        )
        item = resp.get("Item")
        return PromptRecord.model_validate_json(item["body"]) if item else None

    def list_prompts(self, locale: str) -> list[PromptRecord]:
        """All prompt records for a market (query + begins_with)."""
        resp = self._table.query(
            KeyConditionExpression=Key("pk").eq(self._config_pk(locale))
            & Key("sk").begins_with("PROMPT#")
        )
        return [PromptRecord.model_validate_json(i["body"]) for i in resp.get("Items", [])]
