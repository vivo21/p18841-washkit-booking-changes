# WashKit 题包（ClawHunt p18841）

本仓库交付中标 bid 承诺的 **洗车门店预约与次卡三轮回变更** 题包：初始工程、参考解、第二套正确实现、三类规避样本、10 文件 32 例 verifier、完整数据/seed/迁移、来源授权与证据。

- 初始 workspace（solver 可见）：https://github.com/vivo21/p18841-washkit-workspace （`workspace` 分支，26 个文件 = 24 个 `washkit/` 源文件 + `TASK.md` + `README.md`）
- 题包仓库：https://github.com/vivo21/p18841-washkit-booking-changes

## 分支

| 分支 | 内容 |
|---|---|
| `review-p18841`（默认） | 初始 `washkit/` 24 源文件、`TASK.md`、`trajectory.md`、`verifier/`、`solution/` 补丁、`wheelhouse/`、证据与检查工具 |
| `solution-ref` | 参考解：`washkit/` 34 源文件；与 review 的差异即 `solution/fix.patch`（+任务/证据文件） |
| `second-ref` | 第二套正确实现：工位行锁串行（`second.patch`，相对 solution） |
| `evade-1-client-deduction` | 规避 1：信任客户端传入的扣次（`solution/evasions/evade-1-client-deduction.patch`） |
| `evade-2-flat-cross-store` | 规避 2：跨店统一按一次扣、不折算（对应补丁） |
| `evade-3-unlocked-capacity` | 规避 3：先查容量再插入、无工位唯一索引（对应补丁） |

不向 `main` 提交；各分支均不包含真实凭据或本机绝对路径。

## 12 项交付物

1. `TASK.md`
2. `trajectory.md`
3. 初始 `washkit/`（24 源文件，v1）
4. 参考解 `washkit/`（34 源文件，`solution-ref` 分支）
5. 迁移脚本（`washkit/backend/alembic/`；参考解新增 `0002_constraints.py`）
6. `seed_wash`（`washkit/backend/app/seed_wash.py`，`SEED=20261229`）
7. `solution/fix.patch`（初始 → 参考解）
8. `verifier/`（10 文件、32 例）
9. `run.sh` + `verifier/run.sh`
10. `SOURCES.md`
11. `EVIDENCE.md`
12. `MANIFEST.sha256`

附加支撑：`solution/second.patch`、`solution/evasions/*.patch`、`tools/equivalence_check.py`、`wheelhouse/`、`evidence/`。

## 快速开始

```bash
# 1) 离线安装后端依赖（Python 3.13）
python -m venv .venv
. .venv/Scripts/activate          # Linux/macOS: . .venv/bin/activate
python -m pip install --no-index --find-links wheelhouse -r washkit/backend/requirements.txt

# 2) 数据库（只从环境变量读取，仓库无口令）
export WASHKIT_DATABASE_URL='postgresql+psycopg://postgres:<password>@127.0.0.1:5433/washkit_dev'
export WASHKIT_VERIFY_ADMIN_URL='postgresql+psycopg://postgres:<password>@127.0.0.1:5433/postgres'

# 3) 迁移、seed、启动（在 washkit/backend 下）
alembic upgrade head
python -m app.seed_wash
uvicorn app.main:app --host 127.0.0.1 --port 8233

# 4) 前端（Node 22.23.4）
cd washkit/frontend
npm install
npm run build
npm run preview                 # http://127.0.0.1:4173
npm test                        # vitest 2
npm run e2e                     # Playwright（本机 msedge，需要后端与 vite preview）
```

## 验证入口

```bash
# 隐藏 verifier（自动创建 PostgreSQL 模板库与逐用例数据库；只在 env 中读取管理连接）
PYTHON=/path/to/python bash verifier/run.sh -q

# 根入口
bash run.sh verify                         # 等价于 verifier/run.sh -q
PYTHON=/path/to/python bash run.sh visible # 可见后端测试（需 WASHKIT_DATABASE_URL）
bash run.sh frontend                       # 构建 + vitest
bash run.sh offline-install                # 在当前 venv 离线安装
bash run.sh equivalence \
  --reference-backend /path/to/solution/washkit/backend \
  --second-backend /path/to/second/washkit/backend \
  --out evidence/equivalence.json
```

期望判分（通过数/该组总数）：基线 `5/5、1/7、0/5、1/5、0/5、1/5`（合计 8/32）；参考解 32/32；第二实现 32/32；规避分支 `31/32、29/32、31/32`。实际结果、命令与行号证据见 `EVIDENCE.md`；本次实际提交 SHA 与可复跑记录见任务交接 `selfcheck.md`。

## 关键约定

- 时间：`Asia/Shanghai` 业务判断；`WASHKIT_NOW` 或（`WASHKIT_TEST_CLOCK=1` 时的）`X-WashKit-Now` 可注入时钟。
- 店员：`X-Staff-Role: staff`；退款：`Idempotency-Key`。
- 业务冲突 409（`detail.code`），输入校验 422；次卡按车型基础次数 × 消费门店等级系数 + 高峰加扣；B 级 1.5 倍、金额四舍五入到分；退款 `round_half_up(paid × remaining / total)`。
- 数据全部合成（`SEED=20261229`）：12 门店（3 等级）、4 车型、2000 次卡、9000 预约、1200 退款单；无真实车主/门店/消费数据。

## 人工/独立复核说明

平台 AC3 要求“verifier 由工程师独立设计复核”。本题包由执行方完成实现与自动化证据（基线、参考解、第二实现、规避、等价性、前端与真实浏览器），**不冒充真人复核**；工作台另以 `human-review.json` 交接给具名工程师复核。未获得工作台记录的人工确认前，不提交平台、不声称人工复核已通过。

## 来源与授权

详见 `SOURCES.md`。依赖为开源许可证（多数 MIT/BSD；Playwright 实际为 Apache-2.0，已按事实列明）；数据与代码为本任务原创/程序生成，授权覆盖 AI 模型训练与评测及改写。
