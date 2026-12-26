# Research — deerflow.hubspot

## 问题

HubSpot CRM v3 的公司列表与联系人创建 REST 形状是什么？原 DeerFlow `get_companies` / `create_contact` 的字段、默认值、限制与写语义是什么？

## 一手来源

- HubSpot 官方 API 参考：Companies — https://developers.hubspot.com/docs/reference/api/crm/objects/companies
- HubSpot 官方 API 参考：Contacts — https://developers.hubspot.com/docs/reference/api/crm/objects/contacts
- DeerFlow 参考实现（本工作区）：`deerflow-enterprise/source/deer-flow/backend/packages/harness/deerflow/capabilities/business.py` 中 `get_companies`、`create_contact`、`_hubspot`。
- DeerFlow 能力目录（本工作区）：`deerflow-enterprise/source/deer-flow/backend/packages/harness/deerflow/capabilities/builtin.json` 中 `hubspot` 条目（原目录插件声明，含所需 scopes 说明）。

## 调研结论（固定在 0.1.0 的行为）

- 公司列表：`GET https://api.hubapi.com/crm/v3/objects/companies`，查询参数 `limit`、`after`、`properties`、`archived`；响应 `results` 与可选 `paging.next.after`。
- 创建联系人：`POST https://api.hubapi.com/crm/v3/objects/contacts`，body 为 `{"properties": {email, firstname, ...}}`；响应包含 `id` 与 `properties`。
- 认证：`Authorization: Bearer <private app access token>`；原实现读取 `access_token` 凭据。
- 原实现：`get_companies(limit=10, after=None)` 校验 1≤limit≤100、after≤512，固定 properties `name,domain,industry,phone,city,country` 与 `archived=false`，返回 `companies` 与 `next_after`。
- 原实现：`create_contact` 校验 email 正则与 ≤254 字符、字段 ≤1000 字符，body 省略空的可选字段，要求响应有 `id`，返回 `id` 与 `properties`。
- 原实现用 httpx 并限制响应 2 MB；本项目只用标准库 urllib，保持同样的边界。

## 方法说明

本仓库由独立 connector 项目承接 DeerFlow 原 `builtin.json` 的 `hubspot` 能力（用户 R-05：每个 connector 新立项）。
API 事实取自 provider 官方文档与原 DeerFlow 参考实现（`deerflow-enterprise/source/deer-flow/backend/packages/harness/deerflow/capabilities/` 下的 `business.py` 与 `builtin.json`）；
测试全部离线（HTTP 类 connector 用本地 loopback fixture，database connector 用临时 SQLite 文件），不依赖真实凭据或外网。此文件只记录调研结论，不包含任何协议实现。
