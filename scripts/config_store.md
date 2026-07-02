# `config_store.py` — companion map

DynamoDB-backed per-market config store (D11). Read this instead of scanning the module.

## Single-table design
| Entity | PK | SK | Extra attributes |
|---|---|---|---|
| Market config | `MARKET#<locale>` | `CONFIG#<version>` | `gsi1pk=LANG#<group>`, `gsi1sk=MARKET#<locale>`, flat `locale/language/language_group/version/status`, `body` (JSON) |
| Prompt record | `MARKET#<locale>` | `PROMPT#<intent>#<variant>` | `intent`, `variant`, `body` (JSON) |

- **GSI `by_language_group`** (`gsi1pk=LANG#<group>`) → all markets in a language group without a scan.
- Config content is stored as a JSON `body` string **plus flat scalar attributes** for keys/filters.
  This sidesteps DynamoDB nested-map + `Decimal` handling entirely.
- **`status` is authoritative as the flat attribute, not the body.** It's promoted with a cheap
  `update_item`; every read overlays it via `_item_to_config()` (the body's `status` is ignored on
  read). This is why `update_status` + `get_config` stay consistent — the bug the M0 tests caught.

## Method → access path
| Method | DynamoDB call |
|---|---|
| `put_config` / `put_prompt` | `put_item` |
| `get_config` / `get_prompt` | `get_item` |
| `list_config_versions` / `list_prompts` | `query` + `begins_with` on SK |
| `query_by_language_group` | `query` on the GSI |
| `scan_by_language` | `scan` + `FilterExpression` (demo only — prefer the GSI in prod) |
| `update_status` | `update_item` (+ `ConditionExpression` so a missing config raises) |
| `partiql_versions` | `execute_statement` (PartiQL `SELECT * … WHERE pk = ?`) + `TypeDeserializer` |

## Offline / testing (D15)
- `create_table()` is for tests/local only — real infra should be provisioned via IaC.
- Tests run under `moto.mock_aws()`; construct `ConfigStore` inside the mock, or inject a mocked
  `resource=`/`client=`. No network, no creds.
- Suite: `tests/test_config_store.py` (full path) + `tests/test_models.py` (validation).

## Gotchas
- The `datetime.utcnow()` DeprecationWarning in test output is from **botocore**, not this code.
- `config/settings.py` supplies `AWS_REGION` / `DDB_TABLE` / `GSI_NAME` (env-overridable). Secrets
  (AWS keys) stay in the environment, never here.
