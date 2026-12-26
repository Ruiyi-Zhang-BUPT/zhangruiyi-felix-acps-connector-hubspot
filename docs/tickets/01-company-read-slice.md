# 01: 公司分页读取纵切：凭据 + REST 客户端 + get_companies

**What to build:** 第一发 tracer bullet：manifest 声明 `deerflow.hubspot.get_companies`；用 Bearer token 调官方公司列表 REST，返回 `companies` 与 `next_after`；缺 token 抛 `CAPABILITY_UNAVAILABLE`；manifest 可被共享 runtime loader 装载。

**Blocked by:** None (can start immediately)

**Status:** done

- [x] `load_manifests` 成功装载 manifest，`connector_id == deerflow.hubspot`、`capability_count == 2`、`capabilities()` 与 manifest 一致。
- [x] GET `/crm/v3/objects/companies` 的查询串含 limit（默认 10）、固定 properties、archived=false，传 after 时追加；`Authorization: Bearer <token>`。
- [x] 返回 `{"companies": [...], "next_after": ...}`；无 paging 时 `next_after` 为 null；results 非列表时报 `ConnectorError`。
- [x] 缺 `HUBSPOT_TOKEN` 抛 `ConnectorUnavailableError`（`code=CAPABILITY_UNAVAILABLE`），fixture 无请求。
- [x] 非法 limit/after/未知字段抛 `ConnectorInputError` 且无请求；fixture 测试离线通过。
