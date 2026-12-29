# WashKit verifier（10 文件 / 32 例）

verifier 只通过 **HTTP 接口**与 **已文档化的数据库表**验证候选 `washkit/`，不导入候选应用代码。每个用例使用 PostgreSQL 模板库复制出的独立数据库，并启动独立 `uvicorn app.main:app` 进程；可注入时钟通过 `WASHKIT_TEST_CLOCK=1` + 每请求 `X-WashKit-Now` 头固定，不依赖真实当前时间。

## 文件（共 10 个）

| 文件 | 内容 |
|---|---|
| `conftest.py` | 模板库、逐用例数据库、独立服务、HTTP/DB 助手 |
| `test_baseline.py` | 基线回归 5 例 |
| `test_cards_peak.py` | 次卡与高峰 7 例 |
| `test_cross_store_expiry.py` | 跨店与有效期 5 例 |
| `test_noshow_cancel.py` | 爽约与取消 5 例 |
| `test_refund.py` | 退款与折算 5 例 |
| `test_concurrency_permissions.py` | 并发与权限 5 例 |
| `pytest.ini` | pytest 配置 |
| `run.sh` | 运行入口（`verifier/run.sh`） |
| `README.md` | 本文件 |

## 前置条件

- Python 3.13，已安装 `washkit/backend/requirements.txt` 的全部依赖（含 pytest、httpx、psycopg、alembic、uvicorn）。
- PostgreSQL 17 已启动；提供一个**可建库/删库的管理连接**，只在运行时通过环境变量传入，不写入仓库：

```bash
export WASHKIT_VERIFY_ADMIN_URL='postgresql+psycopg://postgres:<password>@127.0.0.1:5433/postgres'
```

- 待测代码位于 `washkit/`（默认取本仓库根目录的 `washkit/`；可用 `WASHKIT_BACKEND_DIR` 指向另一份 `washkit/backend`）。
- `run.sh` 会把 verifier 目录加入 `PYTHONPATH`，从 `verifier/` 目录运行。

## 运行

```bash
cd verifier
PYTHON=/path/to/python ./run.sh -q
```

或从题包根目录：

```bash
PYTHON=/path/to/python bash verifier/run.sh -q
```

首次运行会创建并 seed 一个模板库（`alembic upgrade head` + `python -m app.seed_wash`）；之后每个用例复制模板库、启动服务、执行请求、销毁测试库。模板库与测试库都会在结束后删除。

## 判分口径

| 组 | 用例数 | v1 初始工程期望通过 | 参考解期望 |
|---|---:|---:|---:|
| 基线回归 | 5 | 5 | 5 |
| 次卡与高峰 | 7 | 1 | 7 |
| 跨店与有效期 | 5 | 0 | 5 |
| 爽约与取消 | 5 | 1 | 5 |
| 退款与折算 | 5 | 0 | 5 |
| 并发与权限 | 5 | 1 | 5 |
| **合计** | **32** | **8** | **32** |

v1 初始工程有 1 个“店员不可手改余额”用例因 v1 未提供改余额接口而通过；取消 2 小时规则和“改价参数被拒”属于 v1 既有行为，也通过。其余新需求用例全部失败。

## 规格约定（与 TASK 一致）

- 次卡支付在**预约受理时**扣除当次次数（车型基础次数 × 消费门店等级系数 + 高峰额外次数）；取消时返还，爽约保留已扣次数，核销不再额外扣次。
- 车型基础次数：轿车 1、SUV 2、MPV 3、皮卡 4；门店等级系数：A=1.0、B=1.5、C=2.0。
- 高峰：周末（周六、周日）10:00（含）—14:00（不含）加扣 `peak_extra_times`（默认 1），可配置、可关闭。
- 每次扣次的价值按原店单价 `paid_cents / total_times` 乘以当次扣次，**四舍五入到分**。
- 退款：`round_half_up(paid_cents × remaining_times / total_times)`；退款后剩余次数清零、卡状态 `refunded`；不支持过期卡退款；同一 `Idempotency-Key` 重放返回同一笔退款，不同 key 的并发重复退款只成功一笔。
- 业务冲突统一 409（错误体 `detail.code`），输入校验 422；`payment_token="decline"` 模拟支付失败（409 `payment_failed`），不扣次、不建预约。
- 门店 1（A 级，3 工位）、门店 5（B 级，3 工位）为固定验证门店；干净次卡池为 1901–2000（归属用户 401–500，未被 seed 预约使用）。
