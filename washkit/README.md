# WashKit — 洗车门店预约与次卡

> 本文件在初始工程（`review-p18841` 分支，24 源文件）中描述 v1；在参考解（`solution-ref` 分支，34 源文件）中描述完整实现。参考解在 v1 之上新增次卡、高峰、跨店、有效期、爽约/核销、退款与并发约束，新增文件见文末“参考解新增”。

WashKit 是一个洗车门店预约系统。**初始工程（v1）只支持单次在线支付预约**：查看门店与车型、查看价格、预约、取消、改约、用户预约列表与管理端列表。次卡已经作为历史数据存在于数据库中，但 v1 尚未在服务端支持次卡扣次、跨店折算、有效期提醒、爽约、核销与退款。

> 本题的三个需求变更轮次、业务规则、接口契约与验收标准见仓库根目录的 `TASK.md`。本文件只说明如何启动和运行初始工程。

## 目录

```text
washkit/
  backend/
    requirements.txt        Python 依赖（精确版本）
    pytest.ini              可见测试配置
    alembic.ini             Alembic 配置
    alembic/                迁移环境与版本
    app/
      main.py               FastAPI 入口
      clock.py              可注入时钟
      db.py                 SQLAlchemy 引擎与会话
      models.py             ORM 模型
      schemas.py            请求模型（额外字段一律拒绝）
      routes.py             v1 路由
      seed_wash.py          固定 SEED=20261229 的合成数据脚本
    tests/                  可见回归测试
  frontend/
    React 18 + Vite 5 + TypeScript 5
    src/App.tsx             门店/车型/报价/预约/取消页面
    src/App.test.tsx        vitest 2 组件测试
    e2e/smoke.spec.ts       Playwright 冒烟
```

## 环境

- Python 3.13（本次验证 3.13.14）
- Node.js 22.23.4
- PostgreSQL 17（本次验证 17.6）
- 依赖版本见 `backend/requirements.txt` 与 `frontend/package.json`

数据库连接**只从环境变量读取**，仓库不包含任何口令：

```bash
export WASHKIT_DATABASE_URL='postgresql+psycopg://postgres:<password>@127.0.0.1:5433/washkit_dev'
```

## 启动后端

```bash
cd washkit/backend
python -m venv .venv
. .venv/Scripts/activate            # Linux/macOS: . .venv/bin/activate
pip install -r requirements.txt     # 离线：pip install --no-index --find-links ../../wheelhouse -r requirements.txt
alembic upgrade head
python -m app.seed_wash
uvicorn app.main:app --host 127.0.0.1 --port 8233
```

`seed_wash` 固定使用 `SEED=20261229`，生成 12 家门店（3 个等级）、4 种车型、500 个合成用户、2000 张次卡、9000 条预约与 1200 条退款单。重复执行会清空并重建这些表，结果相同。

### 可注入时钟

- 固定时钟：设置环境变量 `WASHKIT_NOW`（ISO 8601，必须带时区），例如 `2026-12-29T09:00:00+08:00`。
- 测试时钟：设置 `WASHKIT_TEST_CLOCK=1` 后，每个请求可带 `X-WashKit-Now` 头覆盖当次请求的“当前时间”；未设置该环境变量时此头被忽略。
- 未设置时使用系统 UTC 时间。业务判断统一在 `Asia/Shanghai` 本地时间下进行。

## 前端

```bash
cd washkit/frontend
npm install
npm run dev           # http://127.0.0.1:5173
npm run build
npm run preview       # http://127.0.0.1:4173
npm test              # vitest 2
npm run e2e           # Playwright（使用本机 msedge，需要后端 8233 在跑）
```

前端默认请求 `http://127.0.0.1:8233`，可用 `VITE_API_BASE` 覆盖。

## 可见测试

先在一个**可丢弃的数据库**上执行 `alembic upgrade head && python -m app.seed_wash`，再运行：

```bash
cd washkit/backend
WASHKIT_DATABASE_URL='...' WASHKIT_TEST_CLOCK=1 pytest -q
```

可见测试只覆盖 v1 的既有能力（单次预约、取消、改约、价格展示、管理端列表）。隐藏 verifier 位于题包仓库的 `verifier/`，不在本初始工程内。

## 参考解新增（solution-ref）

后端：

- `app/deduction.py`：服务端扣次规则（车型基础次数 × 门店等级系数 + 可配置高峰加扣）与按分取整。
- `app/cards.py`：次卡视图（到期/到期前提醒标记）与流水写入。
- `app/refunds.py`：剩余次数退款、幂等键、跨店已用价值与并发重复退款。
- `app/occupancy.py`：`INSERT ... ON CONFLICT` 条件占用工位与唯一约束配合。
- `app/routes_cards.py`：次卡查询、流水、退款接口（`GET /api/cards`、`GET /api/cards/{id}`、`GET /api/cards/{id}/ledger`、`POST /api/cards/{id}/refund`，退款需 `Idempotency-Key` 头）。
- `app/routes_staff.py`：核销（`POST /api/staff/bookings/{id}/verify`）、爽约（`POST /api/staff/bookings/{id}/no-show`）、配置（`PATCH /api/staff/config`），均需 `X-Staff-Role: staff`。
- `alembic/versions/0002_constraints.py`：工位时段唯一索引与“同用户同店同时段”部分唯一索引（排除已取消）。
- `tests/test_card_rules.py`：次卡扣次与高峰加扣的可见测试。

前端：

- `src/CardPanel.tsx`：次卡查询、到期标记、流水与退款。
- `e2e/card-flow.spec.ts`：次卡支付与查询的 Playwright 流程。

`POST /api/bookings` 在参考解中支持 `payment_method="card"`（必填 `card_id`）；`payment_token="decline"` 模拟支付失败（409 `payment_failed`，不扣次、不建预约）。完整业务规则、错误码与可接受范围以 `TASK.md` 为准。
