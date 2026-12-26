# zhangruiyi-felix-acps-connector-hubspot

ACPs-native connector，重写 DeerFlow `builtin.json` 的 `hubspot` 能力：读取 HubSpot 公司分页并创建联系人（CRM v3 REST）。
原 MCP-only 能力重写为 ACPs 原生 connector；本仓库不包含任何 MCP/A2A 协议实现、SDK 或端点。

- Connector id: `deerflow.hubspot`
- Manifest: `acps-connector.json`（schema `acps-r-connector/v0.2`，api_version `acps-r-connector-api/v0.2`）
- Entrypoint: `acps_connector_hubspot:CONNECTOR`
- Version: `0.1.0`
- Provider AIC: `1.2.156.3088.1.1.34C2.478BDF.3GF546.0JU4`（默认 AIC salt `0x1234` 下可校验）

## 用途

HubSpot CRM。保留原能力的两个工具：`get_companies`（只读分页查询公司）与 `create_contact`（按 email 创建联系人，可选姓名/电话/公司/职位）。只有调用 `create_contact` 才会写入。

## 安装

要求 Python >= 3.12；运行时零第三方依赖（仅标准库）。

```bash
python -m pip install .          # 或 pip install -e .
```

安装后 entrypoint 模块 `acps_connector_hubspot` 在 runtime 的 Python 环境中可 import；也可不安装，只要 `PYTHONPATH=<repo>/src`。

## 环境变量

凭据只在 connector 进程环境中读取，**不**作为 payload 字段、不写入结果或错误消息。

| 变量 | 必填 | 说明 |
|---|---|---|
| `HUBSPOT_TOKEN` | 是 | HubSpot private app access token；需 `crm.objects.companies.read` 与 `crm.objects.contacts.write` |
| `HUBSPOT_BASE_URL` | 否 | 默认 `https://api.hubapi.com`；可指向本地测试 fixture；非回环地址必须 `https` |

缺必填变量时 `invoke` 抛 `ConnectorUnavailableError`：`code == "CAPABILITY_UNAVAILABLE"`，消息以 `CAPABILITY_UNAVAILABLE:` 开头；不发出任何请求，不假成功。

## Capabilities

| capability id | allowed_purposes | max_data_class | allow_raw_sensitive | retention_days |
|---|---|---|---|---|
| `deerflow.hubspot.get_companies` | crm.company.read, crm.enrichment | sensitive_personal | false | 30 |
| `deerflow.hubspot.create_contact` | crm.contact.create, crm.lead.capture | sensitive_personal | true | 30 |

- `capabilities()` 返回与 manifest `capabilities` 完全一致的 list（runtime loader 逐字段对比）。
- 声明的 purpose 用于 runtime 的 purpose 匹配；capability 自身不返回 allow/deny，也不读写 consent/audit store。
- invoke 只接受声明的字段；未知 capability、未知字段、错误类型、越界值抛 `ConnectorInputError`（`ConnectorError` 且是 `ValueError`）。
- 错误类型：`ConnectorError(RuntimeError)` 为基类；`ConnectorInputError(ConnectorError, ValueError)` 为输入/契约错误；`ConnectorUnavailableError(ConnectorError)` 表示凭据/配置缺失。

## 行为

- `deerflow.hubspot.get_companies(limit=10, after=None)` → `GET /crm/v3/objects/companies?limit=<1-100>&properties=name,domain,industry,phone,city,country&archived=false[&after=<cursor>]`，Bearer 认证；返回 `{"companies": [...], "next_after": <str|null>}`；只读。
- `deerflow.hubspot.create_contact(email, firstname, lastname, phone, company, jobtitle)` → `POST /crm/v3/objects/contacts`，body 为 `{"properties": {...}}`，只发送非空字段；返回 `{"id": <id>, "properties": {...}}`。
- email 必须是合法邮箱且不超过 254 字符；可选字段每个不超过 1000 字符；空字符串的可选字段不发送。
- `limit` 1–100（默认 10）；`after` 最多 512 字符；`after` 为空或省略表示第一页；`next_after` 无下一页时为 null。
- 读取公司不会创建记录；创建联系人只在调用 `create_contact` 时写入；写路径没有幂等键，结果不确定时不要自动重试。
- 所有请求 Bearer 认证（`Authorization: Bearer <HUBSPOT_TOKEN>`）、20 秒超时、响应上限 2 MB、不跟随重定向。

## 保证边界

- 只有 `create_contact` 声明 `allow_raw_sensitive=true`（写入必须使用原始邮箱/电话）；是否放行原始敏感值由 runtime 的 consent/policy 决定。
- `get_companies` 的 `max_data_class=sensitive_personal` 但 `allow_raw_sensitive=false`，命中敏感时可被 runtime 掩码。
- 只实现上表能力，不扩展到 provider 的其它 API。
- 不读写 runtime 的 consent/audit store；`invoke` 抛错由 runtime fail-closed 记 `CAPABILITY_UNAVAILABLE`/错误审计，不产生 allow。
- 凭据只从环境变量读取；错误消息不包含 webhook URL、token 或 secret。
- 本地 `http.server` fixture 验证请求形状、认证/签名（如适用）、结果与错误语义，**不等于**真实外部调用成功；真实外部调用验证状态见 `docs/acceptance/README.md`。
- `provider_aic` 使用默认 salt `0x1234` 可校验的示例 AIC；若部署的 runtime 使用不同 `ACPS_AIC_SALT`，需按该 salt 重新签发并更新 manifest（由部署方处理，本仓库不修改 runtime）。
- 版本 `0.1.0` 为初始实现；升级 manifest 属于新 commit，runtime 不热加载。

## 测试

```bash
python -m pytest -o addopts= -q
```

共享 runtime loader 契约测试（`tests/test_runtime_contract.py`）在 `acps_refactored` 可 import 时运行，否则 `importorskip`：

```bash
PYTHONPATH=src:<path-to-acps-refactored>/src python -m pytest -o addopts= -q tests/test_runtime_contract.py
```

TDD 红→绿记录在 `docs/evidence/red.txt` 与 `docs/evidence/green.txt`（测试先写、实现后写；红跑为 `ModuleNotFoundError`，绿跑为本仓库全部测试通过）。

## 与共享 runtime 的注册

```bash
export ACPS_CONNECTOR_SPECS="$(pwd)/acps-connector.json"      # 冒号分隔的绝对路径
export PYTHONPATH="$(pwd)/src:<path-to-acps-refactored>/src"
python -m acps_refactored.native_runtime
```

runtime 启动时经 `acps_refactored.native_runtime.connector_contract.load_manifests` 校验 schema/api_version/字段/`connector_id` 前缀/`provider_aic`/entrypoint import，并对比 `capabilities()` 与 manifest；任何不一致 exit 2（fail-closed）。本仓库不修改 runtime 源码，不自行启动网络服务。

## 文档

- [`docs/research.md`](docs/research.md) — 一手来源调研与固定下来的 API 事实
- [`docs/spec.md`](docs/spec.md) — to-spec 规格（Problem/Solution/User Stories/Decisions/Testing/Out of Scope）
- [`docs/tickets/`](docs/tickets/) — 纵切票据（What to build / Blocked by / AC）
- [`docs/evidence/red.txt`](docs/evidence/red.txt)、[`docs/evidence/green.txt`](docs/evidence/green.txt) — TDD 证据
- [`docs/acceptance/README.md`](docs/acceptance/README.md) — 本地验收与真实外部调用缺口
- [`CHANGELOG.md`](CHANGELOG.md)

## License

Apache-2.0，见 [`LICENSE`](LICENSE)。
