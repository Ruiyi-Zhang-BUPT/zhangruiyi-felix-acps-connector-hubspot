# Spec — deerflow.hubspot (acps_connector_hubspot)

> 来源：DeerFlow 原 `builtin.json` / 原 in-tree 业务能力语义，以及 `docs/research.md` 记录的一手来源。
> 发布方式：本地仓库（独立项目，`main` 分支），未 push；票据在 `docs/tickets/`。

## Problem Statement

DeerFlow 原先只通过 in-tree 的业务 stdio adapter 暴露 HubSpot 公司查询与联系人创建，这两项能力不在 ACPs 原生能力目录中，也不受共享 runtime 的 consent/audit/policy 治理。用户要求原目录插件能力全部 ACPs 原生重写、拆为独立 connector 项目（R-04/R-05），且不能以删除/停用代替。

## Solution

提供独立 repo `zhangruiyi-felix-acps-connector-hubspot`：manifest 声明 `deerflow.hubspot.get_companies` 与 `deerflow.hubspot.create_contact`，entrypoint 的 `CONNECTOR` 用官方 CRM v3 REST（Bearer token）实现同样的读写语义；凭据只从环境变量读取，缺凭据抛 `CAPABILITY_UNAVAILABLE`；共享 runtime 经 `ACPS_CONNECTOR_SPECS` 装载并治理。

## User Stories

1. 作为 CRM 使用者，我想分页读取 HubSpot 公司列表，以便在工具里查看公司信息。
2. 作为调用方，我想用 `limit` 控制每页条数（1–100，默认 10），以便控制返回量。
3. 作为调用方，我想把上一页的 `next_after` 作为 `after` 传入以获取下一页，并在没有下一页时得到 null，以便稳定翻页。
4. 作为调用方，我想让公司查询只带 name/domain/industry/phone/city/country 与 archived=false，以便与原能力一致并减少无关数据。
5. 作为 CRM 使用者，我想按 email 创建联系人，并可填写 firstname/lastname/phone/company/jobtitle，以便录入线索。
6. 作为调用方，我想在可选字段为空时不发送该字段，以便不覆盖/污染联系人属性。
7. 作为调用方，我想在 email 非法、字段过长、出现未知字段或越界 limit 时收到 `ConnectorInputError`，以便在写请求前失败。
8. 作为 runtime 使用者，我想在未配置 `HUBSPOT_TOKEN` 时收到 `CAPABILITY_UNAVAILABLE`，以便不出现假成功。
9. 作为 runtime 使用者，我想在 HubSpot 返回 401/500 等 HTTP 错误或无效 JSON 时得到 `ConnectorError`，以便记错误审计而不是成功。
10. 作为安全审查者，我想让错误消息不含 Bearer token，且连接器不跟随重定向，以便凭据不泄漏、不被重放。
11. 作为安全审查者，我想让只有 `create_contact` 声明 `allow_raw_sensitive=true`，以便读取路径仍受脱敏约束。
12. 作为 runtime 装载方，我想让 manifest 通过 `ACPS_CONNECTOR_SPECS` + `load_manifests` 校验，以便能力目录出现两个 `deerflow.hubspot.*` 能力且 `origin` 为 `deerflow.hubspot`。
13. 作为集成者，我想在仓库内看到红→绿测试证据与本地 fixture 测试，以便不依赖真实凭据也能复核请求形状与写语义。

## Implementation Decisions

- 两个能力 id 固定为 `deerflow.hubspot.get_companies` 与 `deerflow.hubspot.create_contact`（connector_id = `deerflow.hubspot`）。
- 凭据来自环境变量 `HUBSPOT_TOKEN`；`HUBSPOT_BASE_URL` 可选（默认官方 base），用于本地 fixture 与受控代理；不接收 payload 中的凭据/URL。
- 实现只用 Python 标准库 `urllib`；入口为同进程 import 的 `CONNECTOR` 对象，不启动网络服务。
- 保留原语义：`get_companies` 的 limit/after/properties/archived 与返回 `companies`+`next_after`；`create_contact` 的 email/可选字段、空值省略、返回 `id`+`properties`。
- 输入校验：limit 1–100（默认 10）、after ≤512；email ≤254 且匹配邮箱形态；可选字段为字符串且 ≤1000；未知字段拒绝。limit 接受整数数字串以兼容 runtime 传入的数字字符串。
- 出站请求 20 秒超时、响应上限 2 MB、不跟随重定向；Bearer token 只在 header，不出现在 URL 与错误消息。
- 错误分层：`ConnectorInputError`（输入/契约）、`ConnectorError`（HTTP/解析/响应形状/缺 id）、`ConnectorUnavailableError`（缺 token 或非法 base URL；`code = CAPABILITY_UNAVAILABLE`，消息前缀）。
- 声明：`get_companies` purposes `[crm.company.read, crm.enrichment]`、`sensitive_personal`、`allow_raw_sensitive=false`、30 天；`create_contact` purposes `[crm.contact.create, crm.lead.capture]`、`sensitive_personal`、`allow_raw_sensitive=true`、30 天。
- `capabilities()` 返回深拷贝；manifest 与模块内声明由测试断言一致。

## Testing Decisions

- 公共 seam：`CONNECTOR.capabilities()`、`CONNECTOR.invoke(capability_id, payload)`，以及 manifest + 共享 runtime `load_manifests`。只断言外部可观察行为：真实 HTTP 请求、返回结果、异常类型与消息。
- 本地 seam：`http.server` fixture 记录请求；对 GET 解析路径/查询串/Authorization，对 POST 解析 JSON body 与 header；不 mock 内部函数。
- 覆盖：get_companies 分页参数/默认值/返回形状/无效响应；create_contact 全字段与仅 email、空字段省略、缺 id 报错；HTTP 401 与 token 不泄漏；重定向拒绝；缺 token / 非回环 http；全部非法输入；`capabilities()` 防篡改；manifest↔`capabilities()` 一致；共享 loader 装载。
- 预期值来自官方文档与原实现（独立来源），不由被测代码计算。
- TDD 证据：`docs/evidence/red.txt`（实现前 `ModuleNotFoundError`）→ `docs/evidence/green.txt`（36 passed）。
- CI：GitHub Actions 在 Python 3.12 与 3.13 上运行测试；runtime 契约测试在未提供 `acps_refactored` 时 `importorskip`。

## Out of Scope

- 不实现 HubSpot 其它对象/搜索 API、OAuth 流程、批量导入、deal/owner 管理。
- 不实现 contact 更新/删除/去重；不提供幂等键。
- 不实现 consent/audit/policy（由共享 runtime 负责），不自行返回 allow/deny。
- 不包含任何非 ACPs 的协议服务端、SDK 或端点。

## Further Notes

- 真实 HubSpot 凭据未提供：本地 fixture 只验证请求形状与写语义，真实外部调用属 G4 未验证缺口。
- `create_contact` 是写能力：runtime 必须按 purpose/consent 治理；connector 不自行判断 allow/deny。
