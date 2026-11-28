# 模块与边界

领域 AI/ML / 传统ML。竞赛池每班至少留一格检测位不派出。模型是正则逻辑回归。

## 功能模块

| 模块 | 职责 | 子包 | 核心源码 | 独立验证 |
| --- | --- | --- | --- | --- |
| M1 | 单据接收与隔离 | pool_bottles | `src/lanewatch/pool_bottles/service.py` `src/lanewatch/pool_bottles/contracts.py` | `tests/test_pool_bottles.py` |
| M2 | 时点修订与回执切片 | swim_observation | `src/lanewatch/swim_observation/service.py` `src/lanewatch/swim_observation/contracts.py` | `tests/test_swim_observation.py` |
| M3 | 信号编码与样本分布 | bath_signals | `src/lanewatch/bath_signals/service.py` `src/lanewatch/bath_signals/contracts.py` | `tests/test_bath_signals.py` |
| M4 | 模型训练和单据估值 | pool_logit | `src/lanewatch/pool_logit/service.py` `src/lanewatch/pool_logit/contracts.py` | `tests/test_pool_logit.py` |
| M5 | 基线回验与拒识 | assay_quality | `src/lanewatch/assay_quality/service.py` `src/lanewatch/assay_quality/contracts.py` | `tests/test_assay_quality.py` |
| M6 | 工位和容量分派 | pool_routes | `src/lanewatch/pool_routes/service.py` `src/lanewatch/pool_routes/contracts.py` | `tests/test_pool_routes.py` |
| M7 | 渠道会计和历史效果回放 | bath_balance | `src/lanewatch/bath_balance/service.py` `src/lanewatch/bath_balance/contracts.py` | `tests/test_bath_balance.py` |
| M8 | 签发事务、重试与归档 | guardian_log | `src/lanewatch/guardian_log/service.py` `src/lanewatch/guardian_log/contracts.py` | `tests/test_guardian_log.py` |

## 边界复核

| 编号 | 业务或模型后果 | 处理位置 | 验证用例 |
| --- | --- | --- | --- |
| TRAP-31 | 非有限标签会污染拟合 | `src/lanewatch/pool_logit/service.py` | `tests/test_pool_logit.py::test_trap_31_nonfinite_training_target_is_rejected` |
| TRAP-32 | 常量读数导致缩放除零 | `src/lanewatch/bath_signals/service.py` | `tests/test_bath_signals.py::test_trap_32_constant_signal_keeps_nonzero_scale` |
| TRAP-37 | 缺失和真实中位数不可混成一类 | `src/lanewatch/bath_signals/service.py` | `tests/test_bath_signals.py::test_trap_37_missing_flag_has_its_own_feature` |
| TRAP-41 | 未来修订污染当时计划 | `src/lanewatch/swim_observation/service.py` | `tests/test_swim_observation.py::test_trap_41_future_revision_is_not_visible` |
| TRAP-42 | 未成熟标签进训练窗 | `src/lanewatch/swim_observation/service.py` | `tests/test_swim_observation.py::test_trap_42_training_label_at_cutoff_is_mature` |
| TRAP-43 | 未知类别静默自动派工 | `src/lanewatch/assay_quality/service.py` | `tests/test_assay_quality.py::test_trap_43_unknown_cohort_cannot_be_automatically_dispatched` |
| TRAP-44 | 空校准桶显示假零 | `src/lanewatch/assay_quality/service.py` | `tests/test_assay_quality.py::test_trap_44_empty_reliability_bins_have_no_fake_zero` |
| TRAP-51 | 相同冻结窗重复拟合漂移 | `src/lanewatch/pool_logit/service.py` | `tests/test_pool_logit.py::test_trap_51_retraining_same_frozen_window_is_reproducible` |
| TRAP-54 | 批推理顺序影响个单结果 | `src/lanewatch/pool_logit/service.py` | `tests/test_pool_logit.py::test_trap_54_batch_order_does_not_change_a_forecast` |
| TRAP-19 | 裁决顺序随输入排序变化 | `src/lanewatch/pool_routes/service.py` | `tests/test_pool_routes.py::test_trap_19_priority_is_order_independent` |
| TRAP-23 | 隔离窗边界被重复归档 | `src/lanewatch/swim_observation/service.py` | `tests/test_swim_observation.py::test_trap_23_embargo_membership_is_half_open` |
| TRAP-26 | 旧版本覆盖签发 | `src/lanewatch/guardian_log/service.py` | `tests/test_guardian_log.py::test_trap_26_stale_version_preserves_signed_document` |
