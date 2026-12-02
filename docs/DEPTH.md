# 灯塔步道通行许可索引的数据处理

- 领域 AI/ML / 搜索与推荐

## 功能模块

| 模块 | 操作 | 对外入口 | 核心文件 | 测试 |
|---|---|---|---|---|
| M1 词典与上下文 | 输入“栈道通行”，查找当前有效叫法“步道入场”并保留位置。 | lexicon | `src/beaconpermit/trail_names/contracts.py` `src/beaconpermit/trail_names/phrases.py` `src/beaconpermit/trail_names/service.py` | `tests/test_trail_names.py` |
| M2 目录增量与签发 | 步道签发员隔离坏行，签发或恢复灯塔步道通行时段许可相关名册。 | stage、publish、restore | `src/beaconpermit/permit_publication/contracts.py` `src/beaconpermit/permit_publication/changes.py` `src/beaconpermit/permit_publication/service.py` | `tests/test_permit_publication.py` |
| M3 准入和限制 | 入口风级承载和小组人数同时满足。窗口与限制版本按请求时刻读取。 | restrictions | `src/beaconpermit/coastal_closures/contracts.py` `src/beaconpermit/coastal_closures/eligibility.py` `src/beaconpermit/coastal_closures/service.py` | `tests/test_coastal_closures.py` |
| M4 候选发现 | 在可见条目上构建倒排表，结合当前业务的第二个候选来源。 | permit | `src/beaconpermit/entrance_lookup/contracts.py` `src/beaconpermit/entrance_lookup/matching.py` `src/beaconpermit/entrance_lookup/service.py` | `tests/test_entrance_lookup.py` |
| M5 特征兼容 | 按采样和到达双时点读取阵风公里时速，并提供明确的目录兜底。 | observations | `src/beaconpermit/gust_observations/contracts.py` `src/beaconpermit/gust_observations/history.py` `src/beaconpermit/gust_observations/service.py` | `tests/test_gust_observations.py` |
| M6 业务裁决 | 按照目录、匹配证据和实测信号编排撤单回滚后仍安全开放的步道入口。 | permit | `src/beaconpermit/access_windows/contracts.py` `src/beaconpermit/access_windows/selection.py` `src/beaconpermit/access_windows/service.py` | `tests/test_access_windows.py` |
| M7 签发和回读 | 生成撤单回滚后仍安全开放的步道入口的可追溯摘要，根据实时生效版本校验反馈与回读。 | receipt、feedback | `src/beaconpermit/entry_notice/contracts.py` `src/beaconpermit/entry_notice/audit.py` `src/beaconpermit/entry_notice/service.py` | `tests/test_entry_notice.py` |
| M8 到访信号 | 把巡护员在回执上确认的到访接入后续推荐，处理改号、旧号复用、撤回与乱序补报。 | handovers、feedback | `src/beaconpermit/visit_signals/contracts.py` `src/beaconpermit/visit_signals/lineage.py` `src/beaconpermit/visit_signals/history.py` `src/beaconpermit/visit_signals/service.py` | `tests/test_visit_signals.py` |

## 边界与回归验证

| 编号 | 场景 | 常见错误 | 处理方式 | 实现 | 用例 |
|---|---|---|---|---|---|
| TRAP-19 | 同一短语有多个词条 | 解析顺序左右最终词 | 显式优先级和稳定平局规则 | `src/beaconpermit/trail_names/service.py` | `tests/test_trail_names.py::TestGlossary::test_competing_rules_have_deterministic_priority` |
| TRAP-23 | 相邻窗口共用边界 | 边界时刻重复放行 | 按半开区间读取有效窗口 | `src/beaconpermit/coastal_closures/eligibility.py` | `tests/test_coastal_closures.py::TestEligibility::test_adjacent_windows_are_half_open` |
| TRAP-26 | 两位审核员准备同一版增量 | 迟到签发覆盖新目录 | 发布时比较目录世代 | `src/beaconpermit/permit_publication/service.py` | `tests/test_permit_publication.py::TestEdition::test_concurrent_review_cannot_overwrite_newer_generation` |
| TRAP-35 | 准入条件过滤全部候选 | 空候选仍计算相关性或回退旧结果 | 掩码后无结果直接返回原因 | `src/beaconpermit/entrance_lookup/service.py` | `tests/test_service_entry.py::TestBusinessEntry::test_rollback_must_not_resurrect_suspended_result` |
| TRAP-42 | 特征已采集但请求时尚未交付 | 事后看到的读数改变历史顺序 | 同时检查采样与接收时刻 | `src/beaconpermit/gust_observations/history.py` | `tests/test_gust_observations.py::TestSignal::test_future_and_late_arrival_never_enter_early_decision` |
| TRAP-43 | 可见目录为空或没有相关条目 | 空集上错误打分 | 为全过滤与无召回分别编码 | `src/beaconpermit/entrance_lookup/service.py` | `tests/test_entrance_lookup.py::TestRecall::test_empty_corpus_and_zero_relevant_terms_are_distinct` |
| TRAP-45 | 混用全角标识、组合重音与符号 | 替换时偏移落在相邻词 | 每个词保留原文位置范围 | `src/beaconpermit/trail_names/phrases.py` | `tests/test_trail_names.py::TestGlossary::test_original_offsets_with_fullwidth_and_combining_mark` |
| TRAP-50 | 两个通道原始分数尺度不同 | 原始分值较大的路线盖过其他候选 | 按名次融合并用固定输入对账 | `src/beaconpermit/entrance_lookup/matching.py` | `tests/test_entrance_lookup.py::TestRecall::test_reciprocal_rank_resists_raw_score_scale` |
| TRAP-53 | 无关的长查询和当前请求混跑 | 跨请求状态影响当前分数 | 每个查询用自己的词集合与上下文 | `src/beaconpermit/entrance_lookup/service.py` | `tests/test_entrance_lookup.py::TestRecall::test_prior_query_does_not_change_scores_for_current_request` |
| TRAP-54 | 更新词典、目录或权限后继续使用旧回执 | 新版本仍返回旧候选或旧证据 | 为索引键和回执绑定上游版本 | `src/beaconpermit/entry_notice/audit.py` | `tests/test_entry_notice.py::TestReceipt::test_stale_receipt_rejected_even_on_repeat` |
| TRAP-61 | 入口改号后旧号被别的路段复用 | 原路段到访被算到占用旧号的新路段 | 交接链解析，复用未补齐即隔离 | `src/beaconpermit/visit_signals/lineage.py` | `tests/test_visit_signals.py::TestLineage::test_reused_old_number_does_not_receive_the_visit` |
| TRAP-62 | 撤回后乱序补报同一确认 | 已撤回到访被迟到反馈重新计入 | 撤回为终态并按 `linked_action` 抵消确认 | `src/beaconpermit/visit_signals/history.py` | `tests/test_visit_signals.py::TestVisitStateMachine::test_withdrawn_visit_is_never_revived_by_late_confirmation` |
| TRAP-63 | 名册更正发布或回滚后重放到访 | 同一份到访重复计入推荐 | 到访事件以 `action_id` 为主键幂等落库 | `src/beaconpermit/storage.py` | `tests/test_visit_signals.py::TestVisitDesk::test_retry_of_same_visit_is_idempotent_through_rollback` |
| TRAP-64 | 改号与旧号复用同时发生且交接未补齐 | 系统猜测到访归属 | 隔离到补齐交接并发布新标识后才放行 | `src/beaconpermit/visit_signals/lineage.py` | `tests/test_visit_signals.py::TestVisitDesk::test_handover_stream_is_versioned_and_quarantines_ambiguous_visit` |
| TRAP-65 | 查询时刻之后才交付的反馈 | 事后反馈改变历史排序 | 只采纳 `happened<=at` 的到访事件 | `src/beaconpermit/visit_signals/history.py` | `tests/test_visit_signals.py::TestVisitStateMachine::test_feedback_after_decision_does_not_enter_early_ranking` |

版本、金额和数量均以响应中的来源数据复核。单候选倒排分数与解析式对账，放大一路分数后名次融合结果须保持稳定。
