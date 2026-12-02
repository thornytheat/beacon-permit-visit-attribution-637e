# 灯塔步道通行许可索引接口约定

## 查询

请求使用 JSON 对象。`request_id` 在同一读者下唯一，完全相同的重试读取已签发回执。`subject` 关联同一次业务，`text` 是原始查询。`district`、`category` 可限制地区与入口分区，`wind_grade` 描述请求规格。`amount` 与 `limit` 为正整数。`from_request` 关联本读者同一业务的前序回执。

`at` 是 UTC Unix 秒，可省略。目录、词典和观测取当时版本。历史请求仍需通过现在的授权和禁令。目录条目、关闭令和有效期均使用 `[opens, closes)`。

## 目录与限制

一个目录条目由 `identifier`、`title`、`detail`、`source`、`district`、`category`、`tags`、`audience`、`opens`、`closes`、`capacity`、`wind_grade`、`quality`、`fallback`、`flags` 和 `partner` 给出。`sequence` 为来源端单调游标，`upsert` 替换条目，`withdraw` 保留游标并移出当前目录。`fallback` 的单位为 km/h，在没有可用观测时使用。入口风级承载和小组人数同时满足。

`POST /api/admin/stage` 使用 `draft, expected_generation, changes` 准备增量，`publish` 使用 `draft, effective_at` 签发，`restore` 使用 `target_generation, expected_generation, effective_at` 恢复旧内容并保留当前游标。相同编号和版本的相同操作可重试，提交到旧世代会得到 409。`restrictions` 用 `rules` 全量替换现行限制，包含 `kind, selector, subject, opens, closes, reason`。授权的 `subject` 为 `principal:role`，角色须出现在条目 `audience`。

## 检索与在线特征

主通道采用稀有词覆盖，只统计可见且通过准入的目录。第二候选来源为 `phrase_chain`。系统以 `weight / (rrf_floor + rank)` 合并两个通道，原始分数不跨通道直接比较。名次和平分按标识稳定打破。

`observations` 用 `rows` 追加 `gust_kmh`，包含 `identifier, field, sampled, received, schema, unit, value, origin`。`lexicon` 用 `entries` 提交 `source, target, priority, scope`。两者均带 `expected_generation` 与 `effective_at`。第 2 版使用 km/h，第 1 版的 m/s 按 `legacy_factor` 转换。采样与交付两时刻都不晚于查询时才可用，并受 `feature_ttl` 约束。按近三次有效观测的衰减权重平滑，版本兼容后再汇总。

## 签发与反馈

`trail_entrances` 是最终列表，`selection` 是给海岸巡护员的业务摘要。`rejected` 给出过滤原因汇总，未授权条目不参与候选统计。`binding` 记录目录、词典、限制、观测和入口交接版本。上游换版后旧回执返回 `edition_changed`，客户端以新请求编号重新查询。反馈字段为 `request_id, action_id, kind, item_id, note`，同一 `action_id` 可安全重试。

## 到访信号与入口交接

巡护员在回执上确认的到访（`kind=acknowledge`）会计入后续同主体查询的排序：风级与剩余时长仍为首要安全键，确认到访作为次序内的加权提升，相关性是最终平局键。`visit_withdraw` 撤回一次到访，必须带 `linked_action` 指向被撤回的确认；撤回是终态，乱序补报或重试同一确认都不会让它重新计入。反馈时刻晚于查询 `at` 的原始反馈不进入当时排序。

入口改号通过版本化的 `handovers` 管理流发布，条目为 `old_ref, new_ref, effective_at`，可选 `reused_by` 声明旧号已转给其他路段。到访沿改号链解析到原路段的当前标识：链路未生效、成环、旧号被复用而交接未补齐，或目标标识不在当前目录时，到访进入隔离（`quarantined`），不参与任何排序，尤其不会算给占用旧号的新路段；补齐交接且目录发布新标识后自动放行。

回执 `details.visit_basis` 写明推荐采用的到访依据：`applied` 给出每个生效入口的到访次数、衰减分数、半衰期与观测动作链（含改号链路），`quarantined` 给出被隔离到访的原标识、状态、原因与已解析链路。名册更正发布或回滚后，同一 `action_id` 的重试命中主键只返回 `duplicate`，到访不会重复计入。`binding.query_editions.handovers` 绑定交接版本，交接换版后旧回执回读返回 `edition_changed`。
