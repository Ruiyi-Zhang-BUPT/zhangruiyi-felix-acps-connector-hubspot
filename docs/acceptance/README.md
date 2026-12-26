# Acceptance — deerflow.hubspot v0.1.0

## 本地已验收

- [x] `acps-connector.json` 通过共享 runtime `load_manifests`（`tests/test_runtime_contract.py`，`PYTHONPATH=src:<acps-refactored>/src`）。
- [x] `capabilities()` 与 manifest 完全一致；capability 前缀 `<connector_id>.`；所有声明字段合法且无额外字段。
- [x] 本地离线 fixture 测试验证真实请求形状、认证/签名（如适用）、成功结果、拒绝/失败语义与缺凭据 `CAPABILITY_UNAVAILABLE`（见 `docs/evidence/green.txt`）。
- [x] 缺凭据、非法输入、provider 拒绝均不返回成功；错误消息不泄漏 token/webhook/secret。
- [x] 静态自查：对 `src/` 与 `acps-connector.json` 的协议关键词扫描无命中；无协议 SDK/端点/JSON-RPC。

## 真实外部调用（G4 边界）

- [ ] 真实外部调用成功 — **未验证（缺口）**：未提供 HUBSPOT_TOKEN；未读取真实 HubSpot 公司、未创建真实联系人。
- 说明：本地 fixture 通过不能替代真实凭据下的外部调用；缺凭据时 connector 以 `CAPABILITY_UNAVAILABLE` 诚实失败，不计为 G4 完成。

## 运行命令（复现）

```bash
PYTHONPATH=src:<path-to-acps-refactored>/src python -m pytest -o addopts= -q
```
