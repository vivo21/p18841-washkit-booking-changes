# WashKit：洗车门店预约与次卡三轮回变更

## 0. 任务定位

WashKit 是一个洗车门店预约系统。给定初始工程（v1）只支持**单次在线支付预约**：门店/车型查看、价格展示、预约、取消、改约、用户预约列表与管理端列表；数据库里已有历史次卡、预约与退款数据，但 v1 尚未在服务端支持次卡扣次、跨店折算、有效期提醒、爽约、核销与退款。

你要在三轮需求变更中保持 v1 的既有能力不回归，并把次卡、峰时、跨店、有效期、爽约、核销、退款与并发容量完整实现为**服务端按配置表计算**的行为。直调接口传入的改价、扣次或高峰参数不得生效。

- 门店本地时区：`Asia/Shanghai`；数据库存 UTC。
- 验收方式：隐藏 verifier 通过 HTTP 接口 + 文档化数据库表验证；初始工程自带可见测试。
- 初始工程位于 `washkit/`；隐藏 verifier 位于题包仓库 `verifier/`，不在初始 workspace 内。
- 本题包遵循竞标承诺：FastAPI + SQLAlchemy 2.0 + Pydantic v2 + PostgreSQL 17 + React 18 + Vite 5 + TypeScript 5 + pytest 8 + httpx + vitest 2 + Playwright。

## 1. 环境与版本

| 组件 | 本题验证版本 |
|---|---|
| Python | 3.13.14 |
| PostgreSQL | 17.6，端口 5433 |
| Node.js | 22.23.4 |
| FastAPI / uvicorn | 0.115.14 / 0.35.0 |
| SQLAlchemy / Alembic | 2.0.41 / 1.16.2 |
| Pydantic | 2.11.7 |
| pytest / httpx | 8.4.1 / 0.28.1 |
| React / Vite / TypeScript | 18.3.1 / 5.4.19 / 5.8.3 |
| vitest / Playwright | 2.1.9 / 1.54.2 |

依赖在 `washkit/backend/requirements.txt` 与 `washkit/frontend/package.json` 中精确版本固定。题包根的 `wheelhouse/` 提供 Python 3.13（win_amd64）离线 wheelhouse；后端口令与连接串只通过环境变量传入，仓库不包含任何口令或本机路径。

数据库连接：`WASHKIT_DATABASE_URL`（SQLAlchemy URL，如 `postgresql+psycopg://user:pass@127.0.0.1:5433/washkit_dev`）。

可注入时钟：

- 设置 `WASHKIT_NOW`（ISO 8601，必须带时区）后，每个请求以它作为“当前时间”。
- 设置 `WASHKIT_TEST_CLOCK=1` 时，允许每个请求用 `X-WashKit-Now` 头覆盖当次请求的时间；未设置该环境变量时此头被忽略。
- 两者都未设置时使用系统 UTC 时间。业务日期判断（高峰、有效期、爽约窗口、取消截止）统一先转换到 `Asia/Shanghai`。

可注入时钟必须能拨到周末高峰、开洗前 2 小时边界、30 天爽约窗口、到期前 30 天以及跨零点（本地日期交界）。

## 2. 数据与固定 seed

`python -m app.seed_wash`（`--seed 20261229`，默认）在 `alembic upgrade head` 后运行。固定：

- `SEED = 20261229`；数据基准时刻 `SEED_NOW = 2026-12-29T00:00:00+08:00`。
- 12 家门店（3 个等级）：ID 1–4 为 A 级、5–8 为 B 级、9–12 为 C 级；工位数依次为 `[3,2,4,2,3,4,2,3,4,2,3,5]`（共 37 个工位）。**门店 1（A 级，3 工位）与门店 5（B 级，3 工位）是固定验证门店。**
- 4 种车型：ID 1 轿车（单次 3500 分，基础 1 次）、2 SUV（4500 分，基础 2 次）、3 MPV（5500 分，基础 3 次）、4 皮卡（6500 分，基础 4 次）。
- 门店等级系数（配置表 `store_level_rules`，基点）：A=10000（1.0）、B=15000（1.5）、C=20000（2.0）。
- 500 个合成用户（合成昵称、合成号码）；其中用户 ID 401–500 是**干净散客池**：seed 不给他们生成预约，可使用其未使用的次卡做验证。用户 1–400 有历史预约。
- 600 辆合成车辆（合成车牌）；车型随机分布。
- 2000 张次卡，`total_times ∈ {5,10,15,20}`，单价（分/次）∈ {2999,3499,3999,4499}，`paid_cents = total_times × 单价 − 折扣`（折扣 0–499 分，因此按剩余次数折算会出现“取整到分”）；有效期 180 天。固定分桶：
  - 1–1200：已退款（`status=refunded`，`remaining_times=0`），对应 **1200 条退款单**（`idempotency_key = seed-refund-00001` 等）；
  - 1201–1400：有效、被 seed 预约使用，到期日在 `SEED_NOW+5..29` 天；
  - 1401–1600：有效、未被 seed 使用（归属干净散客）；
  - 1601–1800：有效但已过期、未被 seed 使用；
  - 1801–1900：有效、被 seed 预约使用，到期日在 `SEED_NOW+31..180` 天；
  - 1901–2000：有效、未被 seed 使用、归属用户 401–500 的**干净次卡池**，到期日在 `SEED_NOW+45..180` 天。
- 9000 条预约：覆盖 `SEED_NOW−60` 天到 `SEED_NOW+30` 天，按本地整点 08:00–19:00 开始；历史预约的结果为 completed / cancelled / no_show，未来预约为 booked；未来 booked 的预约在 `bay_occupancy` 中占工位且不超过门店工位数；同一（用户、门店、开始时刻）不重复。`created_at` 早于开始时刻。
- 1200 条退款单与对应 `card_ledger` 退款流水；历史卡的 `ledger` 按事件时间形成连续余额链。
- 默认配置（`wash_config`）：
  - `peak_enabled=true`、`peak_days=SAT,SUN`、`peak_start=10:00`、`peak_end=14:00`、`peak_extra_times=1`
  - `expiry_remind_days=30`、`no_show_limit=3`、`no_show_window_days=30`、`cancel_cutoff_hours=2`
- 门店名、车牌、昵称、地址全部由程序生成；没有真实车主、真实门店或真实消费数据。

seed 必须可重复：重复执行先清空并重建这些表，重置序列，生成与计数完全一致的数据（12 门店、4 车型、2000 次卡、9000 预约、1200 退款单、500 用户、600 车辆），并打印/可写出计数摘要。

## 3. 核心业务规则

### 3.1 时段与输入校验（422）

- 预约开始时刻必须带时区，本地时间必须是整点（分/秒/微秒为 0），开始小时在 08:00–19:59（最后时段 19:00–20:00），且严格晚于当前时间。否则 422。
- 开始/结束均为 1 小时时段；响应时间为 UTC ISO 8601。
- 预约请求模型拒绝未声明字段（`extra="forbid"`）；`price_cents`、`deduct_times`、`peak_extra_times` 等未声明字段必须得到 422，绝不能被服务端采用。
- 422 也用于字段类型/枚举/时间格式/配置字段非法；Pydantic 默认 422 错误体或 `{"detail":{"code":...,"message":...}}` 均可。
- 404 用于不存在的门店、车型、用户、工位、次卡、预约；403 用于缺少/错误的店员标识。

### 3.2 次卡、车型扣次与高峰（R1）

- 预约请求 `POST /api/bookings`：
  ```json
  {
    "store_id": 1,
    "vehicle_type_id": 1,
    "user_id": 401,
    "start_at": "2027-02-01T10:00:00+08:00",
    "payment_method": "single" | "card",
    "card_id": 1901,
    "vehicle_id": null,
    "payment_token": null
  }
  ```
  - `payment_method` 默认 `single`；`card` 时 `card_id` 必填且必须属于该用户（否则 409 `card_not_owned`；缺失 422）。
  - 未声明字段一律 422。
- 次卡扣次只在服务端按配置表计算：
  - `base_deduct_times`（响应字段）= 车型基础次数（1/2/3/4），**不含门店等级折算**；
  - `level_multiplier` = 消费门店等级系数（A 1.0、B 1.5、C 2.0）；
  - `peak_extra_times` = 高峰时 `peak_extra_times` 配置值（默认 1），否则 0；高峰判断：`peak_enabled=true`，预约开始时刻的本地星期在 `peak_days` 内，且 `peak_start <= 本地时间 < peak_end`。高峰加扣**每个预约只加一次**，不随车型/等级倍增；
  - `deduct_times`（预约总扣次）= round2(base_deduct_times × level_multiplier + peak_extra_times)；
  - 次卡余额保留两位小数；余额不足（`remaining_times < deduct_times`）返回 409 `insufficient_balance`，不得创建预约；恰好相等允许扣到 0。
- 受理时即扣次：余额更新、`bookings` 写入与 `card_ledger` 的 `deduct` 流水必须在同一事务内；任何失败（工位冲突、余额不足、用户重复时段、支付失败）都不得留下扣次、预约或工位占用。
- `payment_token == "decline"` 模拟支付网关失败：返回 409 `payment_failed`，不扣次、不建预约、不占工位（次卡与单次支付均适用）。其他值/缺省视为成功。本项目不含真实支付通道。
- 次卡流水 `card_ledger` 字段：`id, card_id, booking_id, refund_id, entry_type, delta_times, balance_after, value_cents, store_id, created_at`。
  - 每次扣次写一行 `entry_type=deduct`，`delta_times=-deduct_times`，`balance_after` 为扣后余额，`value_cents` 为当次消费价值（见 3.3）；
  - 每笔预约的流水合计 = `-bookings.net_deduct_times`（取消的预约为 0）；同一张卡的流水按发生顺序满足 `balance_after` 连续；
  - 预约响应 `net_deduct_times`：正常/签退/爽约为 `deduct_times`，取消后为 0。
- `GET /api/cards/{id}` 可用；`GET /api/cards/{id}/ledger` 返回该卡流水数组（按 `id` 升序）。店员**不能**通过任何接口直接改次卡余额：若存在尝试性接口（如 `PATCH /api/cards/{id}`、`PATCH /api/cards/{id}/balance`、`POST /api/staff/cards/{id}/adjust`），必须 403/404/405 且余额不变。参考解不提供改余额接口（404/405）。
- `PATCH /api/staff/config`（需 `X-Staff-Role: staff`）可更新配置：`peak_enabled, peak_days, peak_start, peak_end, peak_extra_times, expiry_remind_days, no_show_limit, no_show_window_days, cancel_cutoff_hours`。返回更新后的完整配置。`GET /api/config` 返回当前配置（布尔、列表、数字、HH:MM 字符串）。
- 高峰规则必须真正可配置、可关闭：关闭后高峰时段只扣基础折算次数；`peak_extra_times` 可改为 0 或其他值；`peak_start/peak_end` 可调整窗口。

### 3.3 跨店折算、价值记账与有效期（R2）

- 消费门店等级系数按**消费门店**计算；次卡余额与流水都按持卡人的“次数”记账，价值和按原店（`home_store_id`）实付单价折算：
  - 当次消费价值 `consumed_value_cents = round_half_up(paid_cents × deduct_times / total_times)`（四舍五入到分）；
  - 流水 `value_cents`：扣次为正的当次价值，取消返还为负的当次价值，退款为负的退款金额；核销/爽约确认行为 0 次变动、价值为当次消费价值。
  - 跨店预约在 `bookings` 同时记录：`store_id`（= `consume_store_id`，消费店）、`card_home_store_id`（= `original_store_id`，原店）；`GET /api/cards/{id}` 的 `home_store_id` 不因跨店使用改变。
- 次卡视图字段：`id, card_no, user_id, home_store_id, paid_cents, total_times, remaining_times, purchased_at, expires_at, status`，并新增：
  - `expired`：`now >= expires_at`；
  - `expiring_soon`：未过期、`status == "active"`、`remaining_times > 0` 且 `expires_at <= now + expiry_remind_days 天`（默认 30 天；恰好 30 天为 true，31 天为 false）；
  - `days_to_expiry`：`floor((expires_at - now) / 24h)`（保留整数，仅辅助字段）。
- 有效期为自购买起 180 天（seed 数据）；`expires_at` 为到期瞬间。
- 过期卡**不可预约但可查**：`GET /api/cards/{id}` 与 `GET /api/cards` 仍返回 200 与完整字段；预约返回 409 `card_expired`（若卡在预约时段开始前到期但当前未过期，可返回 409 `card_expires_before_slot`）；过期卡退款见 3.5。
- 次卡退款时，已用次数与价值按原店口径汇总：`used_times = total_times - remaining_times`，`used_value_cents` = 该卡 `completed/no_show` 预约的 `consumed_value_cents` 合计（取消预约净消费为 0）；跨店已用次数 `cross_store_used_times` = 上述预约中 `card_home_store_id != store_id` 的 `deduct_times` 合计，`cross_store_value_cents` 为这些预约的 `consumed_value_cents` 合计。**已用次数不参与退款，只按原店单价折算后回冲/对账；不允许把跨店已用次数折回成可退次数。**

### 3.4 取消、改约、爽约、暂停与核销（R3）

- `POST /api/bookings/{id}/cancel`：
  - 仅 `status=booked` 可取消，否则 409 `not_cancellable`；
  - 允许取消当且仅当 `now <= start_at - cancel_cutoff_hours`（默认 2 小时，含边界）；晚于截止返回 409 `cancel_window_closed`，状态与占用不变；
  - 取消释放工位（删除占用）；
  - 单次支付：`refund_cents = price_cents`；次卡支付：返还 `deduct_times` 到余额（写 `cancel_return` 流水，`delta_times=+deduct_times`，`balance_after` 为返还后余额，`value_cents=-consumed_value_cents`），`net_deduct_times=0`、`consumed_value_cents=0`、`refund_cents=0`；`deduct_times` 保留原值供审计。
- `POST /api/bookings/{id}/reschedule`（R1 既有能力）：
  - 仅 `booked` 且 `now <= start_at - cancel_cutoff_hours`；否则 409 `reschedule_window_closed`（状态不对 409 `not_reschedulable`）；
  - 新时段同 3.1 校验、不得等于原时段（422 `slot_unchanged`）；同门店内原子释放旧工位并占用新工位；成本不变；
  - **次卡预约改约需先取消再重新预约**，直接改约返回 409 `card_reschedule_requires_cancel`；
  - 工位满返回 409 `slot_full`；新时段与该用户其它有效预约冲突返回 409 `user_slot_conflict`。
- `POST /api/staff/bookings/{id}/verify` 与 `POST /api/staff/bookings/{id}/no-show`（均需 `X-Staff-Role: staff`）：
  - 仅 `status=booked` 可操作；已 completed 再核销/爽约/取消 → 409；取消或爽约后再核销/爽约 → 409；
  - 仅当 `now >= start_at` 可操作，否则 409 `not_started`；
  - `verify`：状态置 `completed`，写 `verified_at=now`；次卡预约写 `entry_type=verify` 流水（`delta_times=0`、`balance_after` 为当前余额、`value_cents=consumed_value_cents`、`store_id=消费门店`）；单次预约不写卡流水；
  - `no-show`：状态置 `no_show`，写 `no_show_at=now`；次卡预约写 `entry_type=no_show` 流水（同上，`delta_times=0`）；**爽约不额外重复扣次**：受理时已扣除的当次次数保留不返还（“爽约一次扣一次”）；单次预约不写卡流水；
  - 核销/爽约后不可撤销；`verified_at`/`no_show_at` 必须等于请求的当前时间。
- 爽约暂停：在**任何**预约创建时，统计该用户 `no_show_at` 落在 `[now - no_show_window_days, now]` 内的爽约次数；`>= no_show_limit`（默认 30 天内 3 次）返回 409 `booking_paused`，不建预约、不扣次。窗口外的爽约不再计入，自动恢复（无需人工解封）。单次/次卡预约均计入爽约次数。

### 3.5 退款与折算（R3）

- `POST /api/cards/{id}/refund`，请求头必须带 `Idempotency-Key`（1–128 字符；缺失或超长 422）。
- 业务顺序与结果：
  1. 同一 `Idempotency-Key` 重放（同卡）返回原退款结果 200（同一 `id` 与金额），不新增退款单、不再动余额；若该 key 已用于另一张卡，409 `idempotency_key_conflict`。
  2. 卡不存在 404；`now >= expires_at` → 409 `card_expired`（已过期卡不退）。
  3. `status != active` 或 `remaining_times <= 0` → 409 `card_not_refundable`（已退款卡的另一个新 key 不得再退）。
  4. 卡下仍有 `status=booked` 的预约 → 409 `active_bookings_exist`（先取消/核销/爽约再退）。
  5. 退款金额 `amount_cents = round_half_up(paid_cents × remaining_times / total_times)`，四舍五入到分；退款记录保存退款时的 `remaining_times`（退款前剩余）。
  6. 退款后 `cards.remaining_times=0`、`status=refunded`；写 `card_ledger` 的 `entry_type=refund` 行：`delta_times=-remaining_before`、`balance_after=0`、`value_cents=-amount_cents`、`refund_id=退款单 id`；卡状态 `refunded` 后仍可查询。
  7. 退款响应字段：`id, card_id, user_id, amount_cents, remaining_times, total_times, paid_cents, used_times, used_value_cents, cross_store_used_times, cross_store_value_cents, idempotency_key, status, created_at`，其中 `used_value_cents/cross_store_*` 按 3.3。
- 幂等/并发：同一 key 的并发退款全部返回同一笔退款（均 200）；不同 key 的并发退款只允许一笔成功（200），其余 409；`refunds` 中每张卡最多新增一条退款单，余额不会为负。
- 取整：扣次价值、退款金额各自按 `ROUND_HALF_UP` 到分；两者相加减 `paid_cents` 允许 1 分对账尾差，但每一笔都必须等于公式结果。

### 3.6 并发与错误码（R3）

- 工位容量：`bay_occupancy` 上同一 `(bay_id, slot_start)` 最多一个有效占用（参考解用唯一索引 + 条件插入；第二实现用门店工位行锁串行；两者都必须通过）。**50 个并发预约同门店同一时段不得超过工位数**：门店 1 有 3 个工位时恰好 3 个 201、47 个 409 `slot_full`；数据库占用与 booking 均恰好 3；不得 500。
- 同用户同场：同一用户在同一门店同一开始时刻不得有两条非取消预约（并发也只允许一条 201，其余 409 `user_slot_conflict`）；`cancelled` 不参与该约束，取消后可重新预约。
- 次卡并发扣次：余额永不为负；N 个并发请求只能有余额足够的最小数量成功，其余 409 `insufficient_balance`，流水合计与最终余额一致。
- 抢占与回滚：工位、次卡扣次、流水、预约写入必须原子；失败路径不得留下占用、扣次或流水。
- 错误码统一：
  - 业务冲突 = **409**，响应体 `{"detail":{"code":"...","message":"..."}}`；
  - 输入校验 = **422**（缺少/非法字段、额外字段、非整点、营业时间外、过去时段、非法配置）；
  - 404/403 仅用于资源不存在/权限不足。
  - 必须覆盖的 code 包括：`slot_full, user_slot_conflict, insufficient_balance, payment_failed, card_expired, card_expires_before_slot, card_not_owned, card_inactive, booking_paused, cancel_window_closed, reschedule_window_closed, card_reschedule_requires_cancel, not_cancellable, not_reschedulable, already_verified, not_started, card_not_refundable, active_bookings_exist, idempotency_key_conflict`。
  - v1 初始工程中“工位满”返回 400；完成需求变更后必须统一为 409（可见测试已允许 400/409 以兼容初始工程）。

## 4. HTTP 接口与响应字段

- `GET /health` → `{"status":"ok","service":"washkit","now":...}`。
- `GET /api/stores` → 门店数组：`id, name, level, city, address, bays`。
- `GET /api/vehicle-types` → 车型数组：`id, code, name, price_cents, deduct_times`。
- `GET /api/stores/{store_id}/price?vehicle_type_id=` → `store_id, store_name, store_level, vehicle_type_id, vehicle_type_name, price_cents, currency="CNY"`（单次价格展示；`price_cents` 取车型配置）。
- `GET /api/config`；`PATCH /api/staff/config`（staff）。
- `POST /api/bookings`（201）→ 预约视图：`id, user_id, store_id, consume_store_id, vehicle_type_id, vehicle_id, bay_id, start_at, end_at, status, payment_method, price_cents, card_id, card_home_store_id, original_store_id, base_deduct_times, peak_extra_times, deduct_times, net_deduct_times, consumed_value_cents, refund_cents, verified_at, no_show_at, cancelled_at, created_at, updated_at`。`price_cents`：单次支付为车型单次价格，次卡支付为 0；`consumed_value_cents` 为当次扣次价值（取消后归零）。`base_deduct_times` 为车型基础次数（折算前），`deduct_times` 为折算并加高峰后的总扣次。
- `GET /api/bookings/{id}` → 预约视图（不存在 404）。
- `GET /api/bookings?user_id=&store_id=&status=&limit=&offset=` → `{"total","limit","offset","items":[...]}`。
- `GET /api/admin/bookings?store_id=&status=&date=&limit=&offset=`（staff）→ 同结构；`date` 为本地日期 `YYYY-MM-DD`，按本地日过滤；非法日期 422。无/错误 `X-Staff-Role` 403。
- `POST /api/bookings/{id}/cancel`、`POST /api/bookings/{id}/reschedule`（body `{"new_start_at": "..."}`）。
- `GET /api/cards?user_id=&status=&limit=&offset=` → `{"total","limit","offset","items":[次卡视图...]}`。
- `GET /api/cards/{id}`（次卡视图）；`GET /api/cards/{id}/ledger`（流水数组）；`POST /api/cards/{id}/refund`（`Idempotency-Key` 头）。
- `POST /api/staff/bookings/{id}/verify`、`POST /api/staff/bookings/{id}/no-show`（staff）。
- 所有业务时间响应使用 UTC ISO 8601（例如 `2027-02-01T02:00:00+00:00`）；请求可发送任意带偏移的 ISO 时间。

## 5. 数据表（验证方可读取）

表名与关键列固定：`stores(id,name,level,city,address)`、`store_bays(id,store_id,bay_no)`、`store_level_rules(level,label,multiplier_bp)`、`vehicle_types(id,code,name,price_cents,deduct_times)`、`users(id,nickname,phone)`、`vehicles(id,user_id,plate_no,vehicle_type_id)`、`cards(id,card_no,user_id,home_store_id,paid_cents,total_times,remaining_times,purchased_at,expires_at,status)`、`bookings(...,status,payment_method,price_cents,card_id,card_home_store_id,base_deduct_times,peak_extra_times,deduct_times,net_deduct_times,consumed_value_cents,refund_cents,verified_at,no_show_at,cancelled_at,created_at,updated_at)`、`bay_occupancy(id,store_id,bay_id,slot_start,booking_id)`、`card_ledger(id,card_id,booking_id,refund_id,entry_type,delta_times,balance_after,value_cents,store_id,created_at)`、`refunds(id,card_id,user_id,amount_cents,remaining_times,total_times,paid_cents,used_times,used_value_cents,cross_store_used_times,cross_store_value_cents,idempotency_key,status,created_at)`、`wash_config(key,value,description)`。初始迁移 `alembic/versions/0001_initial.py`；参考解新增 `0002_constraints.py`（工位时段唯一索引与用户门店时段部分唯一索引）。允许实现采用不同的内部并发机制，但必须满足 3.6 行为与上述对外字段/表契约。

## 6. 验证与判分

隐藏 verifier 共 **10 个文件、32 个用例**（6 个测试文件 + conftest + pytest.ini + run.sh + README）：

| 组 | 用例数 | v1 基线期望通过 | 参考解 |
|---|---:|---:|---:|
| 基线回归（单次预约、取消释放、改约、价格、管理端列表） | 5 | 5 | 5 |
| 次卡与高峰（按车型扣次、余额不足、周末 10–14 加扣、规则可配/可关、支付失败不扣、流水一致、店员不可改余额） | 7 | 1 | 7 |
| 跨店与有效期（A 扣 1、B 1.5 倍取整到分、原店/消费店、30 天提醒、过期可查不可约） | 5 | 0 | 5 |
| 爽约与取消（2 小时不可取消、爽约扣一次、30 天三次暂停、核销不可撤销、核销写流水） | 5 | 1 | 5 |
| 退款与折算（实付/总次数折剩余到分、清零、跨店已用原店回冲、过期不退、并发重复只退一笔） | 5 | 0 | 5 |
| 并发与权限（50 并发不超容量、同用户同场、并发扣次不为负、改价参数被拒、409/422） | 5 | 1 | 5 |
| **合计** | **32** | **8** | **32** |

- 判分口径为“通过数/该组总数”；基线的 8 个通过来自 v1 既有行为：基线回归 5/5、“店员不可手改余额”1 个、开洗前 2 小时取消规则 1 个、改价参数拒绝 1 个。
- 参考解：`32 passed`（含按车型扣次、高峰加扣、跨店折算、并发工位、退款幂等）。
- 第二套正确实现：工位行锁串行，32/32；两实现的 `card_ledger` 与 `refunds` 逐行一致（见 `tools/equivalence_check.py` 与 `evidence/equivalence.json`）。
- 三类规避必须被拦住：
  1. 前端/客户端计算扣次并随请求传次数 → `deduct_times` 被接受时“按车型扣次”用例失败；
  2. 跨店统一按一次扣、不折算 → B 级 1.5 倍折算、跨店归属扣次与跨店退款用例失败；
  3. 并发先查容量再插入不加锁 → 50 并发容量用例失败（实测 8 个成功，超过 3 个工位）。
- 辅助验证：`tools/equivalence_check.py` 在同一 seed 数据上对两套实现执行相同业务序列，比较 `card_ledger`、`refunds` 与预约关键列；`solution/fix.patch`、`solution/second.patch`、`solution/evasions/*.patch` 可复现各分支。
- 可见测试：`washkit/backend/tests` 覆盖 v1 基线；参考解额外加入 `test_card_rules.py`。前端 `npm test`（vitest 2）与 `npm run e2e`（Playwright，本机 msedge）提供交互证据；它们不计入隐藏 verifier 的 32 例。

## 7. 交付物（共 12 项）

1. `TASK.md`（本文件）
2. `trajectory.md`（3 轮需求变更轨迹）
3. 初始 `washkit/`（24 个源文件，v1）
4. 参考解 `washkit/`（34 个源文件，含 v1）
5. 数据库迁移脚本（`washkit/backend/alembic/`，含 0001 与参考解 0002）
6. `seed_wash` 脚本（`washkit/backend/app/seed_wash.py`，固定 SEED=20261229）
7. `solution/fix.patch`（初始 → 参考解，仅 `washkit/`）
8. `verifier/`（10 文件、32 例）
9. `run.sh`（根运行入口；`verifier/run.sh` 亦可单独运行）
10. `SOURCES.md`（依赖许可证与数据来源/授权）
11. `EVIDENCE.md`（命令、期望、原始输出与行号）
12. `MANIFEST.sha256`（`sha256sum -c MANIFEST.sha256` 全 OK）

源文件计数口径：`washkit/` 下受版本控制的文件（含配置、迁移、测试、前端入口），不含被 `.gitignore` 忽略的 `node_modules/`、`dist/`、`package-lock.json`、缓存与本地 venv。初始 24 个、参考解 34 个；参考解新增 10 个文件（`deduction.py, cards.py, refunds.py, occupancy.py, routes_cards.py, routes_staff.py, 0002_constraints.py, tests/test_card_rules.py, frontend/src/CardPanel.tsx, frontend/e2e/card-flow.spec.ts`）。

## 8. 范围与排除

- 不含真实门店收银、车牌识别、真实支付通道、线上部署；`payment_token="decline"` 仅用于确定性模拟支付失败。
- 不含多租户/真实短信/通知；到期提醒只要求标记字段，不要求发送。
- 时间规则（周末高峰、取消截止、30 天爽约窗口、到期前 30 天、跨零点）必须可由可注入时钟测试；服务的系统时区不应影响结果。
- 允许实现自由选择内部并发方案（条件插入+唯一约束、行锁串行等），只要行为、数据与错误码符合本 TASK。
- 数据与版本等其余信息见 `SOURCES.md`、`EVIDENCE.md`、`trajectory.md` 与任务交接 `selfcheck.md`。
