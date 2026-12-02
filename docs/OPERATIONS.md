# 值班操作

步道签发员可在终端用 `PYTHONPATH=src python3 -m beaconpermit demo --dirty` 复核登记册变更。

1. 查看 `initial` 下的业务结果及其版本。`changes.feed.rejected` 列出应退回的数据行。
2. 使用 `current.binding` 核对新目录、词典、限制和观测世代。`signals.reason` 告知某个建议所用的兜底来源。
3. 使用新的请求编号重试被版本变化拦下的回读。若需要恢复目录内容，先通过 `versions` 取当前世代，再用 `load restore` 提交恢复请求。

`sample_data/working_register.json` 是值班开始时的登记。`sample_data/operational_changes.json` 给出来源重发、冲突条目、过期时段及迟到的观测。运行目录 `state/` 存放 SQLite 持久化数据。启用多进程查询时只共享数据库卷，避免运行中复制 WAL 文件。

## 入口改号与到访隔离

巡护员确认的到访会影响后续推荐，回执 `details.visit_basis` 列出实际采用的到访依据与被隔离项。入口改号时通过 `handovers` 管理流发布交接（需 `SEARCH_OPERATOR_KEY`）：

```sh
python3 -m beaconpermit load handovers handovers.json
```

文档含 `expected_generation, effective_at, handovers[]`，每条交接给 `old_ref, new_ref`，旧号已转给其他路段时加 `reused_by`。改号与旧号复用同时发生而交接未补齐时，相关到访保持 `quarantined`，不会算给占用旧号的路段；补齐交接并在目录发布新标识后自动放行。撤回到访用 `kind=visit_withdraw` 并带 `linked_action`，撤回终态不受迟到补报影响。
