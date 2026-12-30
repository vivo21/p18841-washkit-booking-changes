# solution 补丁

所有补丁都以题包根目录为工作目录，只改 `washkit/`，可在 `review-p18841` 的干净工作树应用。

| 补丁 | 基线 | 结果 | 说明 |
|---|---|---|---|
| `fix.patch` | `review-p18841`（初始 24 文件） | `washkit/` 34 文件 | 参考解：次卡、高峰、跨店、有效期、爽约/核销、退款幂等、条件占用 + 唯一约束 |
| `second.patch` | 已应用 `fix.patch` | `washkit/` 34 文件（`occupancy.py` 改为工位行锁串行） | 第二套正确实现；32/32，且流水/退款逐行一致 |
| `evasions/evade-1-client-deduction.patch` | 已应用 `fix.patch` | 接受客户端 `deduct_times` 并据此扣次 | 被“按车型扣次/客户端覆盖”用例拦截（31/32） |
| `evasions/evade-2-flat-cross-store.patch` | 已应用 `fix.patch` | 忽略门店等级系数（统一 1.0） | 被 B 级 1.5 倍、跨店归属扣次、跨店退款用例拦截（29/32） |
| `evasions/evade-3-unlocked-capacity.patch` | 已应用 `fix.patch` | 先查容量再插入、无工位时段唯一索引 | 被 50 并发容量用例拦截（31/32，实测 8 成功 > 3 工位） |

## 应用

```bash
# 参考解
git switch review-p18841
git apply solution/fix.patch

# 第二实现
git apply solution/fix.patch
git apply solution/second.patch

# 规避（任选其一）
git apply solution/fix.patch
git apply solution/evasions/evade-1-client-deduction.patch
```

分支 `solution-ref`、`second-ref`、`evade-1-client-deduction`、`evade-2-flat-cross-store`、`evade-3-unlocked-capacity` 包含对应补丁与同样版本的 `verifier/`、`TASK.md`、`wheelhouse/`。`solution/fix.patch` 是竞标要求的交付物；其余补丁与分支用于区分度与等价性验证。

补丁不包含 `washkit/frontend/package-lock.json`、`node_modules/`、`dist/` 或本机 venv。
