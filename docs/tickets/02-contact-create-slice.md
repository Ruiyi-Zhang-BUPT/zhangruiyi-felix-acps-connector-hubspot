# 02: 创建联系人写路径

**What to build:** 在同一 REST 客户端上增加 `deerflow.hubspot.create_contact`：POST 联系人 properties、只发送非空可选字段、校验 email/字段长度、返回 id 与 properties；明确写能力边界。

**Blocked by:** 01-company-read-slice.md

**Status:** done

- [x] POST `/crm/v3/objects/contacts`，body 为 `{"properties": {email, ...非空可选字段}}`，Bearer 认证。
- [x] 仅 email 时 body 只有 email；空字符串的可选字段被省略。
- [x] email 非法/超 254、可选字段非字符串或超 1000、未知字段均抛 `ConnectorInputError`，不产生请求。
- [x] 响应缺 id 时抛 `ConnectorError`；成功返回 `{"id": ..., "properties": {...}}`。
- [x] 该能力声明 `allow_raw_sensitive=true`、`max_data_class=sensitive_personal`、两个 purposes；读取能力保持 `allow_raw_sensitive=false`。
