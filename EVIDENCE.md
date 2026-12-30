# EVIDENCE — 命令、期望、原始输出与行号

> 本文件是题包内的证据索引。所有原始输出保存在 `evidence/logs/`（UTF-8）与 `evidence/equivalence.json`、`evidence/verifier-summary.json`。实际提交 SHA、全新 clone 复验与工作台交接状态见任务交接 `selfcheck.md`。
> 复跑环境：Python 3.13.14、Node 22.23.4、PostgreSQL 17.6（127.0.0.1:5433）。数据库口令/管理连接只从环境变量读取，本仓库无凭据。

## 1. 版本与环境

- `evidence/logs/versions-runtime.log`（行 1–11）：`python=Python 3.13.14`、`node=v22.23.4`、`npm=10.9.9`、`psql (PostgreSQL) 17.6`、`postgres_cluster=17`、`playwright=1.54.2`、`vitest=2.1.9`、`react=18.3.1`、`vite=5.4.19`、`typescript=5.8.3`。
- `evidence/logs/versions.log`（行 1–9）：FastAPI 0.115.14、SQLAlchemy 2.0.41、Pydantic 2.11.7、Alembic 1.16.2、pytest 8.4.1、httpx 0.28.1、uvicorn 0.35.0、psycopg 3.2.9；由离线安装后的全新 venv 导入打印。
- `evidence/logs/wheelhouse-offline-install.log`（行 33）：`Successfully installed Mako-1.4.3 ... fastapi-0.115.14 ... SQLAlchemy-2.0.41 ...`；命令：
  ```bash
  python -m pip install --no-index --find-links wheelhouse -r washkit/backend/requirements.txt
  ```
  该 venv 只由 Python 3.13 创建，无任何在线安装步骤。

## 2. 隐藏 verifier（10 文件 / 32 例）

运行命令（模板库与被测服务由 `verifier/conftest.py` 自动创建，逐用例独立数据库 + 独立 uvicorn）：

```bash
export WASHKIT_VERIFY_ADMIN_URL='postgresql+psycopg://postgres:<password>@127.0.0.1:5433/postgres'
export PYTHON=/path/to/python3.13
bash verifier/run.sh -q --tb=short
```

### 2.1 判分账（逐组通过数/总数）

来源：`evidence/verifier-summary.json`（由原始日志解析）与各日志末尾行。

| 被跑分支 | 基线 5 | 次卡高峰 7 | 跨店有效期 5 | 爽约取消 5 | 退款 5 | 并发权限 5 | 合计 | 日志与行号 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `review-p18841`（初始 24 文件） | 5 | 1 | 0 | 1 | 0 | 1 | **8/32** | `baseline-verifier.log` 行 170：`24 failed, 8 passed in 85.63s` |
| `solution-ref`（参考解 34 文件） | 5 | 7 | 5 | 5 | 5 | 5 | **32/32** | `reference-verifier.log` 行 2：`32 passed in 81.65s` |
| `second-ref`（行锁第二实现） | 5 | 7 | 5 | 5 | 5 | 5 | **32/32** | `second-verifier.log` 行 2：`32 passed in 82.03s` |
| `evade-1-client-deduction` | 5 | 6 | 5 | 5 | 5 | 5 | **31/32** | `evade1-verifier.log` 行 10：`FAILED test_cards_peak.py::test_card_deduction_by_vehicle_type_and_client_override_rejected`；行 11：`1 failed, 31 passed` |
| `evade-2-flat-cross-store` | 5 | 7 | 3 | 5 | 4 | 5 | **29/32** | `evade2-verifier.log` 行 25–27：`test_b_level_store...`、`test_cross_store_booking_records...`、`test_cross_store_used_times...` 失败；行 28：`3 failed, 29 passed` |
| `evade-3-unlocked-capacity` | 5 | 7 | 5 | 5 | 5 | 4 | **31/32** | `evade3-verifier.log` 行 10：`FAILED test_concurrency_permissions.py::test_50_concurrent_bookings_do_not_exceed_bay_capacity`；行 11：`1 failed, 31 passed`；行 8 显示 6 个成功（工位仅 3 个） |

初始基线通过数口径与期望一致：基线回归 5/5；次卡与高峰仅“店员不可手改余额”通过（v1 没有该接口）；爽约与取消仅“开洗前 2 小时不可取消”通过（v1 既有规则）；并发与权限仅“改价参数被拒”通过（v1 `extra=forbid`）；跨店与有效期、退款与折算为 0/5。

### 2.2 TASK 条款 → verifier 用例 → 实际结果

| # | TASK 条款 | verifier 用例（`verifier/`） | 初始 → 参考解 |
|---:|---|---|---|
| 1 | §4 单次预约成功、价格 3500 | `test_baseline.py::test_baseline_single_booking_success` | 通过 → 通过 |
| 2 | §3.4 取消释放工位 | `test_baseline_cancel_releases_bay` | 通过 → 通过 |
| 3 | §3.4/§4 改约（单次） | `test_baseline_reschedule_moves_booking` | 通过 → 通过 |
| 4 | §4 价格展示（A/B 级同价、车型 3500/4500） | `test_baseline_price_display` | 通过 → 通过 |
| 5 | §4 管理端列表（staff、过滤、分页） | `test_baseline_admin_list` | 通过 → 通过 |
| 6 | §3.2 按车型扣次 + 直调 `deduct_times` 被拒 | `test_cards_peak.py::test_card_deduction_by_vehicle_type_and_client_override_rejected` | 失败 → 通过 |
| 7 | §3.2 余额不足拒约（含扣到 0 边界） | `test_insufficient_balance_rejects_booking` | 失败 → 通过 |
| 8 | §3.2 周末 10:00–14:00 加扣一次及边界 | `test_weekend_peak_window_adds_one_deduction` | 失败 → 通过 |
| 9 | §3.2 高峰规则可配置/可关闭/可改窗口 | `test_peak_rule_is_configurable_and_can_be_disabled` | 失败 → 通过 |
| 10 | §3.2 支付失败不扣次、不建预约 | `test_payment_failure_does_not_deduct` | 失败 → 通过 |
| 11 | §3.2 次卡流水与预约逐条一致（取消/爽约/核销） | `test_card_ledger_matches_bookings_row_by_row` | 失败 → 通过 |
| 12 | §3.2 店员不可手改余额 | `test_staff_cannot_adjust_card_balance` | 通过 → 通过 |
| 13 | §3.3 A 级店扣一次 | `test_cross_store_expiry.py::test_a_level_store_deducts_one` | 失败 → 通过 |
| 14 | §3.3 B 级 1.5 倍、ROUND_HALF_UP 到分 | `test_b_level_store_converts_by_1_5_and_rounds_to_cents` | 失败 → 通过 |
| 15 | §3.3 跨店原店/消费店归属 | `test_cross_store_booking_records_original_and_consuming_store` | 失败 → 通过 |
| 16 | §3.3 到期前 30 天标记（10/30/31 天、到期、过期） | `test_expiring_soon_marker_uses_30_day_window` | 失败 → 通过 |
| 17 | §3.3 过期卡不可约但可查 | `test_expired_card_cannot_be_booked_but_stays_queryable` | 失败 → 通过 |
| 18 | §3.4 开洗前 2 小时不可取消（含 2 小时边界） | `test_noshow_cancel.py::test_cancel_is_rejected_within_two_hours_of_start` | 通过 → 通过 |
| 19 | §3.4 爽约一次扣一次（不重复扣、写 no_show 流水） | `test_no_show_forfeits_exactly_one_wash` | 失败 → 通过 |
| 20 | §3.4 30 天三次爽约暂停与窗口后恢复 | `test_three_no_shows_in_30_days_pause_booking` | 失败 → 通过 |
| 21 | §3.4 核销后不可撤销 | `test_verified_booking_cannot_be_reversed` | 失败 → 通过 |
| 22 | §3.4 核销写流水字段 | `test_verification_writes_ledger_row` | 失败 → 通过 |
| 23 | §3.5 剩余次数按实付/总次数折算到分 | `test_refund.py::test_refund_remaining_times_rounded_to_cents` | 失败 → 通过 |
| 24 | §3.5 退款清零、二次拒绝、同 key 重放 | `test_refund_clears_remaining_and_second_refund_conflicts` | 失败 → 通过 |
| 25 | §3.3/§3.5 跨店已用按原店折算回冲 | `test_cross_store_used_times_are_reversed_at_home_store_value` | 失败 → 通过 |
| 26 | §3.5 已过期卡不退 | `test_expired_card_is_not_refundable` | 失败 → 通过 |
| 27 | §3.5 并发重复退款只退一笔（同 key/不同 key） | `test_concurrent_duplicate_refunds_only_once` | 失败 → 通过 |
| 28 | §3.6 50 并发不超工位容量（门店 1 恰好 3） | `test_concurrency_permissions.py::test_50_concurrent_bookings_do_not_exceed_bay_capacity` | 失败 → 通过（规避 3：失败） |
| 29 | §3.6 同用户同场不重复占用 | `test_same_user_same_slot_is_not_double_occupied` | 失败 → 通过 |
| 30 | §3.6 次卡并发扣次余额不为负 | `test_concurrent_card_deductions_never_go_negative` | 失败 → 通过 |
| 31 | §3.1/§3.2 直调接口改价参数被拒 | `test_direct_api_price_override_is_rejected` | 通过 → 通过 |
| 32 | §3.1/§3.6 错误码 409/422 | `test_error_codes_are_409_and_422` | 失败 → 通过 |

### 2.3 规避命中与区分度（原始行号）

- **规避 1（前端/客户端计算扣次并传 `deduct_times`）**：`evidence/logs/evade1-verifier.log` 行 10–11。请求带 `deduct_times=0.5` 时被 201 接受并扣 0.5（响应中 `deduct_times:0.5`），与测试要求 422 冲突；其余 31 例通过。
- **规避 2（跨店统一按一次扣、不折算）**：`evidence/logs/evade2-verifier.log` 行 25–28。B 级店 `deduct_times` 变成 1.0 而非 1.5，命中 B 级折算、跨店归属、跨店退款 3 例；其余 29 例通过。
- **规避 3（先查容量再插入、不加锁/去掉工位时段唯一索引）**：`evidence/logs/evade3-verifier.log` 行 8–11。50 并发请求实测 6 个成功，超过门店 1 的 3 个工位；其余 31 例通过。
- **第二套正确实现**：`second-ref` 用 `SELECT ... FOR UPDATE` 锁住门店全部工位行串行分配；`evidence/logs/second-verifier.log` 行 2：`32 passed in 82.03s`。

### 2.4 两实现流水/退款逐行等价

命令：

```bash
python tools/equivalence_check.py \
  --reference-backend <solution-ref>/washkit/backend \
  --second-backend <second-ref>/washkit/backend \
  --out evidence/equivalence.json
```

- `evidence/logs/equivalence.log` 行 1：`EQUIVALENCE_OK ledger_rows=12 refund_rows=2 booking_rows=5`。
- `evidence/equivalence.json`：`equal=true`、`counts={ledger_rows:12, refund_rows:2, booking_rows:5}`；`reference` 与 `second` 两个快照逐行相等。场景覆盖次卡 1901/1902：按车型扣次、B 级跨店高峰 SUV、取消返还、皮卡爽约、跨店核验、两次退款（含跨店已用价值回冲）。两实现使用同一 seed、同一注入时钟、同一业务序列，比较 `card_ledger`、`refunds` 与预约关键列。

## 3. 可见测试、前端与真实浏览器

- 初始可见后端：`evidence/logs/visible-baseline.log` 行 8：`5 passed, 1 warning in 1.95s`（`tests/test_baseline.py`，在全新 `alembic upgrade head` + `seed_wash` 的数据库上）。
- 参考解可见后端：`evidence/logs/visible-reference.log` 行 8：`7 passed, 1 warning in 5.39s`（基线 5 + `test_card_rules.py` 2）。
- 初始前端：`evidence/logs/frontend-baseline.log` 行 23：`Tests 2 passed (2)`（`npm run build` + `npm test`）。
- 参考解前端：`evidence/logs/frontend-reference.log` 行 23：`Tests 3 passed (3)`（包含次卡支付请求携带 `card_id` 的断言）。
- Playwright 真实浏览器（本机 Edge 通道；后端 8233 + vite preview 4173）：`evidence/logs/e2e-reference.log` 行 30–32：`e2e\card-flow.spec.ts` 与 `e2e\smoke.spec.ts` 两项通过，`2 passed (2.4s)`。命令：`cd washkit/frontend && npm run e2e`（`playwright test e2e`）。

## 4. 竞标承诺 → 交付物/文件 → 测试/证据

| 竞标承诺（bid 原文） | 交付物 / 文件 | 测试 / 证据 |
|---|---|---|
| 题目：洗车门店预约与次卡三轮回变更；AC1 题包 `TASK.md、trajectory.md、washkit/、solution/fix.patch、verifier 10 文件 32 例` | `TASK.md`；`trajectory.md`（3 轮）；`washkit/` 初始 24 + 参考解 34；`solution/fix.patch`；`verifier/` 10 文件 | 本文件 §2.2（32 例映射）；`evidence/verifier-summary.json`；`washkit/` 文件计数；`verifier/README.md` |
| 技术栈 FastAPI 0.115 + SQLAlchemy 2.0 + Pydantic v2 + PostgreSQL 17 + React 18 + Vite 5 + TypeScript 5 + pytest 8 + httpx + vitest 2 + Playwright | `washkit/backend/requirements.txt`、`washkit/frontend/package.json`（精确版本）；`verifier/conftest.py` 使用 PostgreSQL 模板库 | `versions.log`、`versions-runtime.log`；`reference-verifier.log`（PostgreSQL 实跑）；`frontend-*.log`、`e2e-reference.log` |
| AC2 独立启动：离线 wheelhouse、`alembic upgrade head`、`seed_wash`、`uvicorn app.main:app --port 8233`、`vite preview`；Python 3.13、Node 22.23.4、PostgreSQL 17.6（5433）、Playwright；可注入时钟 | `wheelhouse/`（29 wheel）；`washkit/backend/alembic/versions/0001_initial.py`、`seed_wash.py`；`washkit/backend/app/clock.py`（`WASHKIT_NOW` / `WASHKIT_TEST_CLOCK` + `X-WashKit-Now`）；`washkit/frontend/vite.config.ts`（preview 4173） | `versions-runtime.log`；`wheelhouse-offline-install.log` 行 33；`e2e-reference.log` 行 32（vite preview + uvicorn 8233 实际服务）；`verifier` 逐用例启动 uvicorn；TASK §1/§2 |
| AC3 verifier 基线回归 5、次卡高峰 7、跨店有效期 5、爽约取消 5、退款 5、并发权限 5 = 32；基线预期 5/5、1/7、0/5、1/5、0/5、1/5 | `verifier/test_baseline.py`、`test_cards_peak.py`、`test_cross_store_expiry.py`、`test_noshow_cancel.py`、`test_refund.py`、`test_concurrency_permissions.py`、`conftest.py`、`pytest.ini`、`run.sh`、`README.md`（共 10 文件，测试函数 32 个） | `baseline-verifier.log` 行 170（8/32）；`verifier-summary.json` 逐组通过数；TASK §6 表 |
| AC4 参考解 `git apply` 后 32 passed；按车型扣次/高峰/跨店/并发/退款输出 | `solution/fix.patch`；`solution-ref` 分支 | `reference-verifier.log` 行 2：`32 passed`；等价性业务场景见 `equivalence.json`（含按车型扣次/高峰/跨店/爽约/退款流水） |
| AC4 三类规避：前端算扣次、不折算、无锁占用分别被计价例/折算例/并发例拦住 | `solution/evasions/evade-1-client-deduction.patch`、`evade-2-flat-cross-store.patch`、`evade-3-unlocked-capacity.patch`；对应分支 | `evade1-verifier.log` 行 10–11；`evade2-verifier.log` 行 25–28；`evade3-verifier.log` 行 8–11 |
| AC4 第二套正确实现：工位行锁串行，对照条件更新 + 唯一约束；同跑 32 例；两实现次卡流水与退款金额逐行一致 | `solution/second.patch`；`second-ref` 分支；`tools/equivalence_check.py`；`evidence/equivalence.json` | `second-verifier.log` 行 2：`32 passed`；`equivalence.log` 行 1：`EQUIVALENCE_OK ledger_rows=12 refund_rows=2 booking_rows=5` |
| AC5 SOURCES 列 FastAPI、SQLAlchemy、Pydantic、React、Vite、pytest、httpx、Playwright 许可证（MIT 与 BSD） | `SOURCES.md`（逐项列出实际许可证；**Playwright 实际 Apache-2.0、TypeScript Apache-2.0、psycopg LGPL-3.0**，未按错误括号伪造为 MIT/BSD；该事实冲突已在 SOURCES/selfcheck 说明） | `SOURCES.md` §1；本文件 §5 冲突记录 |
| 数据：固定 `SEED=20261229`，12 门店（3 等级）、4 车型、2000 次卡、9000 预约、1200 退款单；门店名/车牌/昵称全合成，授权覆盖改写 | `washkit/backend/app/seed_wash.py`；`evidence/logs/e2e-seed.log`；`washkit/backend/app/models.py`；`SOURCES.md` §2–3 | `e2e-seed.log`（seed 摘要 JSON：stores 12、store_bays 37、vehicle_types 4、users 500、vehicles 600、cards 2000、bookings 9000、refunds 1200、card_ledger 3754、bay_occupancy 3045）；`TASK.md` §2 |
| 交付物清单：TASK、3 轮 trajectory、washkit 初始 24 与参考解 34、迁移与 seed、fix.patch、verifier 10/32、run.sh、SOURCES、EVIDENCE、MANIFEST；共 12 项 | 对应文件全部在仓库；`MANIFEST.sha256` 校验 | `TASK.md` §7；`sha256sum -c MANIFEST.sha256`（本次交接 selfcheck）；`solution/README.md` |
| 时间锚点与 72h 窗口、含 2 轮修订；T0+24h 题面/3 轮/初始工程，T0+48h 参考补丁 + 32 例，T0+60h 第二实现 + 实测 | `TASK.md`、`trajectory.md`、`solution/fix.patch`、`verifier/`、`second-ref`、`equivalence.json` | 本文件 §2–3；接受时间与交付时间见任务 `selfcheck.md`；未超过平台截止 `2027-01-01T03:57:06Z` |
| 排除真实收银、车牌识别、支付通道、线上部署；时间规则由可注入时钟测试 | `TASK.md` §1、§8；`payment_token="decline"` 模拟；`clock.py` | `TASK.md` §8；`verifier` 的周末/2h/30 天/到期边界用例；`e2e` 不依赖真实支付 |
| verifier 10 文件 32 例（不缩水）与第二实现/规避样本验收 | `verifier/` 实际文件数 10；测试函数 32；`second-ref`、3 个规避分支 | `find verifier -type f`/`git ls-files verifier`（见 selfcheck）；`verifier-summary.json` |

## 5. 已发现的竞标原文与事实/平台差异及处理

1. **许可证括号不一致**：竞标 AC5 写“许可证（MIT 与 BSD）”，但 Playwright 实际为 Apache-2.0，TypeScript 为 Apache-2.0，psycopg 为 LGPL-3.0。处理：`SOURCES.md` 按真实许可证逐项列出，不篡改许可证；其余核心八项中 FastAPI/SQLAlchemy/Pydantic/React/Vite/pytest 为 MIT，httpx 为 BSD-3-Clause。
2. **平台 AC3 要求“verifier 由工程师独立设计复核”**：竞标原文没有单独写“真人签字”，但平台 AC 明确出现“工程师独立设计复核”。处理：执行方完成全部自动化与 AI 可见审查证据后，按工作台“人工复核交接”流程提交 `human-review.json`（`required=true, mode="human"`）请求具名工程师复核；**没有伪造真人复核/签字**，未确认前不提交平台、不声称已完成人工复核（见任务 `selfcheck.md`）。
3. **v1 工位满状态码与 R3“统一 409”**：初始 v1 返回 400（旧行为）；第三轮要求业务冲突统一 409。处理：参考解与第二实现返回 409；初始可见测试兼容 `400/409`，隐藏 verifier 的“错误码 409/422”用例要求 409，因此基线该用例失败、参考解通过（符合竞标“并发权限 1/5”的基线预期）。

## 6. 当前限制（如实）

- 无真实支付、车牌识别、收银、线上部署；支付失败用 `payment_token="decline"` 模拟。
- 次卡预约受理时即扣次（冻结）；取消按 2 小时规则返还；爽约保留已扣次数且不额外重复扣；核销不再额外扣次并写 0 变动确认流水。该生命周期在 TASK §3.2/§3.4 明确。
- 次卡预约改约要求先取消再重订（TASK §3.4）；v1 单次改约保持可用。
- `washkit/frontend/package-lock.json` 不入库（`.gitignore`），前端依赖版本由 `package.json` 精确固定；后端 wheelhouse 已随包提供。
- verifier 通过 `WASHKIT_VERIFY_ADMIN_URL` 动态创建/删除测试数据库，需要运行环境提供 PostgreSQL 管理连接；仓库不含口令。
- 本次题包内日志来自各分支本地复跑；最终全新 clone 复验结果、commit SHA 与人工复核状态记录在任务交接 `selfcheck.md`。
