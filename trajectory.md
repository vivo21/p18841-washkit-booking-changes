# WashKit 三轮需求变更轨迹

> 对应竞标承诺：`trajectory.md（3 轮：次卡扣次与高峰、跨店折算与有效期、爽约与退款）`。本文件记录从 v1 初始工程开始的三轮真实需求变更；每一轮都要求保留前一轮与 v1 的既有能力。

## 起点：v1 单次预约系统

- 能力：门店/车型查看、单次价格展示、单次在线支付预约、取消（开洗前 2 小时截止）、改约（单次）、用户预约列表、管理端列表。
- 数据：仓库已有合成门店、车型、用户、车辆、2000 张次卡（含 1200 张历史已退款卡）、9000 条预约、1200 条退款单；但服务端没有次卡扣次、跨店、有效期、爽约、核销、退款接口。
- 已知问题：次卡靠店员纸质登记，跨店没有折算规则，预约不到店不扣次，退款由店长口头定金额。
- 初始代码：`washkit/` 24 个源文件；初始可见测试 5 项；初始 verifier 期望 8/32 通过（基线回归 5、店员不可改余额 1、2 小时取消规则 1、改价参数拒绝 1）。

## 第 1 轮：次卡扣次与高峰

**用户需求（原意）**：把次卡做成真正的服务端能力。按车型扣不同次数；周末 10:00–14:00 高峰加扣一次；加扣规则可配置、可关闭；余额不足拒约；支付失败不扣次；次卡流水与预约逐条一致；店员不能手改余额；v1 单次预约不回归。直调接口传入的改价/扣次参数必须无效。

**变更范围**：

- 服务端计价：`vehicle_types.deduct_times`（轿车 1、SUV 2、MPV 3、皮卡 4）、`store_level_rules`、`wash_config` 的时段/加扣配置；`deduct_times` 只在服务端算。
- 预约受理：`payment_method="card"` + `card_id`；余额、预约、`card_ledger` 的 `deduct` 流水同事务；不足/支付失败/工位冲突全部回滚。
- 支付失败模拟：`payment_token="decline"` → 409 `payment_failed`。
- 店员权限：核销/爽约/配置接口需 `X-Staff-Role: staff`；不提供改余额接口；尝试改余额的路径必须 403/404/405 且余额不变。
- 接口：`POST /api/bookings` 支持次卡；`GET /api/cards/{id}`、`GET /api/cards/{id}/ledger`；`PATCH /api/staff/config`；`GET /api/config`。
- 新增文件：`app/deduction.py`、`app/cards.py`、`app/routes_cards.py`（含退款）、前端 `src/CardPanel.tsx` 等（最终参考解共 34 个 `washkit/` 源文件）。

**本轮验收**（隐藏 verifier 组“次卡与高峰”7 例）：

1. 按车型扣不同次数（并验证直调 `deduct_times` 被 422 拒绝）；
2. 余额不足拒约（余额恰 0 边界）；
3. 周末 10:00–14:00 加扣一次（09:00/10:00/13:00/14:00 边界与周日）；
4. 加扣规则可配置、可关闭（关闭、加扣值改 2、窗口改 11:00–13:00）；
5. 支付失败不扣次（次卡与单次都验证）；
6. 次卡流水与预约逐条一致（扣次/取消/爽约/核销后仍成立）；
7. 店员不可手改余额。

**回归**：v1 单次预约、取消、改约、价格、管理端列表 5 例继续通过。

## 第 2 轮：跨店折算与有效期

**用户需求（原意）**：次卡跨店通用要有规则。A 级店扣一次，B 级店按 1.5 倍折算并取整到分；跨店预约同时记录原店与消费店；到期前 30 天提醒标记；过期卡不可预约但可查。金额按分记账，价值按原店实付单价折算。

**变更范围**：

- 消费店等级决定扣次：A=1.0、B=1.5、C=2.0（配置表 `store_level_rules`）；`base_deduct_times` 为车型基础次数，`deduct_times = round2(base × 等级系数 + 高峰加扣)`。
- 当次价值：`consumed_value_cents = round_half_up(paid_cents × deduct_times / total_times)`；流水 `value_cents` 同值；取消返还负数回冲。
- `bookings.card_home_store_id`（原店）与 `bookings.store_id`（消费店）同时记录；响应 `original_store_id` / `consume_store_id`。
- 次卡视图新增 `expired`、`expiring_soon`（30 天窗口，含恰好 30 天）、`days_to_expiry`；查询接口不因过期拒绝；预约返回 409 `card_expired`；过期卡退款在第 3 轮明确为 409 `card_expired`。
- seed 分桶固定：`cards` 1401–1600、1901–2000 为干净未使用卡（其中 1901–2000 归属干净用户 401–500）；store 1（A，3 工位）、store 5（B，3 工位）为固定验证门店。
- 部分文件（`app/deduction.py`、`app/cards.py`、`app/routes_cards.py`、`app/routes.py`、`app/models.py`、迁移 `0002_constraints.py`）在本轮扩展；最终参考解文件总数保持 34。

**本轮验收**（隐藏 verifier 组“跨店与有效期”5 例）：

1. A 级店扣一次；
2. B 级店按 1.5 倍折算、取整到分（选出 1.5 倍正好落在半分上的干净卡，验证 ROUND_HALF_UP 到分）；
3. 跨店预约归属原店与消费店（`original_store_id` = 卡原店、`consume_store_id` = 消费店、卡原店不变）；
4. 到期前 30 天提醒标记（10 天/30 天/31 天/到期瞬间/过期 1 秒）；
5. 过期卡不可预约但可查（409 `card_expired`，GET 仍 200 且剩余次数不变）。

**回归**：第 1 轮 7 例与 v1 基线 5 例继续通过；规避“跨店统一按一次扣不折算”应在 B 级折算、跨店归属扣次、跨店退款相关用例失败。

## 第 3 轮：爽约、核销、退款与并发

**用户需求（原意）**：预约不到店也要有代价；开洗前 2 小时不可取消；爽约一次扣一次，30 天内爽约三次暂停预约；店员核销后不可撤销，核销结果写流水；剩余次数退款按实付/总次数 × 剩余次数折算到分，退款后次数清零；跨店已用次数按原店折算回冲；已过期卡不退；并发重复退款只退一笔；50 并发预约不超工位容量；同用户同场不重复占用；次卡并发扣次余额不为负；直调接口改价参数被拒；错误码统一 409/422。

**变更范围**：

- 取消：截止时间由配置 `cancel_cutoff_hours`（默认 2 小时，含边界）控制；释放工位；单次退全款；次卡返还次数并写 `cancel_return` 流水。
- 核销/爽约：`app/routes_staff.py`；需 staff；仅 booked 且 `now >= start_at` 可操作；写 `verify` / `no_show` 流水（0 次变动、记录消费价值）；核销/爽约后不可撤销；爽约保留已扣次数，不额外重复扣。
- 暂停：预约创建时统计 30 天内 `no_show_at` 次数；≥3 → 409 `booking_paused`；窗口外自动恢复。
- 退款：`app/refunds.py`；`Idempotency-Key`；公式 `round_half_up(paid_cents × remaining_times / total_times)`；退款后清零并 `status=refunded`；过期不退；有 `booked` 预约先拒绝（409 `active_bookings_exist`）；响应记录 `used_times/used_value_cents/cross_store_used_times/cross_store_value_cents`；同一 key 并发都返回同一笔（200），不同 key 并发只一笔成功；数据库 `refunds.idempotency_key` 唯一。
- 并发：`bay_occupancy` 的唯一 `(bay_id, slot_start)` 与 `bookings` 的部分唯一 `(user_id, store_id, start_at) WHERE status <> 'cancelled'`；参考解用 `INSERT ... ON CONFLICT DO NOTHING` 条件占用（`app/occupancy.py`）；第二套正确实现用门店工位行锁 `SELECT ... FOR UPDATE` 串行（`second-ref` 分支）；二者都 32/32，流水与退款逐行一致。
- 错误码：业务冲突统一 409 `detail.code`；输入/额外字段 422；v1 的工位满 400 在第三轮改为 409 `slot_full`。
- 三类规避样本：`evade-1-client-deduction`（接受客户端 `deduct_times`）、`evade-2-flat-cross-store`（忽略门店等级）、`evade-3-unlocked-capacity`（先查容量再插入、去掉工位时段唯一索引）。

**本轮验收**（隐藏 verifier 其余 15 例）：

- “爽约与取消”5 例：2 小时边界（含恰好 2 小时可取消/2 小时 01 秒禁止）、爽约精确损失一次、30 天三次暂停与窗口后恢复、核销后不可撤销、核销流水字段。
- “退款与折算”5 例：剩余次数公式、清零与二次拒绝/同 key 重放、跨店已用价值回冲、过期不退、并发同 key 8 请求与不同 key 6 请求。
- “并发与权限”5 例：50 并发容量（门店 1 恰好 3 成功）、同用户同场 6 并发仅一条、次卡 10 并发扣次（余额 5 恰好 5 成功）、`price_cents` 额外字段 422、全满时段 409 + 非整点 422。

**最终基线判分账**：初始工程 8/32 通过（基线 5/5、次卡高峰 1/7、跨店 0/5、爽约 1/5、退款 0/5、并发权限 1/5）；参考解 32/32；第二实现 32/32；规避分支分别 31/32、29/32、31/32。详细命令与原始输出见 `EVIDENCE.md` 与任务交接 `selfcheck.md`。
