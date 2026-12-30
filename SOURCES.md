# SOURCES — 依赖许可证与数据来源/授权

## 1. 代码与依赖来源

WashKit 题包的业务代码（初始 24 源文件 + 参考解新增 10 源文件）、TASK/trajectory/verifier/seed 脚本与证据由本任务为 ClawHunt 问题 #18841 原创编写，未复制其它任务或第三方项目的业务代码。

| 组件 | 版本（本题验证） | 许可证 | 用途 |
|---|---|---|---|
| FastAPI | 0.115.14 | MIT | 后端 Web 框架 |
| SQLAlchemy | 2.0.41 | MIT | ORM / 数据库访问 |
| Pydantic | 2.11.7 | MIT | 请求/配置模型与校验 |
| Alembic | 1.16.2 | MIT | 迁移 |
| uvicorn | 0.35.0 | BSD-3-Clause | ASGI 服务器 |
| psycopg / psycopg-binary | 3.2.9 | LGPL-3.0 | PostgreSQL 驱动 |
| pytest | 8.4.1 | MIT | 后端测试 / verifier |
| httpx | 0.28.1 | BSD-3-Clause | HTTP 客户端与测试 |
| React / react-dom | 18.3.1 | MIT | 前端 |
| Vite | 5.4.19 | MIT | 构建 / preview |
| TypeScript | 5.8.3 | Apache-2.0 | 前端类型检查与编译 |
| @vitejs/plugin-react | 4.7.0 | MIT | Vite React 插件 |
| vitest | 2.1.9 | MIT | 前端组件测试 |
| jsdom | 26.1.0 | MIT | vitest DOM 环境 |
| @testing-library/react | 16.3.0 | MIT | React 测试工具 |
| @playwright/test（Playwright） | 1.54.2 | Apache-2.0 | 真实浏览器 E2E |
| @types/react / @types/react-dom | 18.3.23 / 18.3.7 | MIT | 类型声明 |
| starlette | 0.46.2 | BSD-3-Clause | FastAPI 运行时依赖 |
| anyio | 4.17.0 | MIT | Starlette 运行时依赖 |
| certifi / h11 / httpcore / idna | 随锁定版本 | MPL-2.0 / MIT / BSD-3-Clause / BSD-3-Clause | httpx 传递依赖 |
| Mako / MarkupSafe | 随锁定版本 | MIT / BSD-3-Clause | Alembic 传递依赖 |
| tzdata | 2026.6 | Apache-2.0 | IANA 时区数据（Python 包） |
| click / colorama / pygments / pluggy / iniconfig / packaging | 随 wheelhouse | BSD-3-Clause / BSD-3-Clause / BSD-2-Clause / MIT / MIT / Apache-2.0 | 工具传递依赖 |

说明：

- 竞标原文 AC5 写作“许可证（MIT 与 BSD）”。逐项核对后，上表大多数为 MIT/BSD 系；**Playwright 的实际许可证是 Apache-2.0**，TypeScript 也是 Apache-2.0，psycopg 为 LGPL-3.0。本文件按实际许可证列明，不把非 MIT/BSD 组件写成 MIT/BSD；这不改变其开源可用性与训练/评测授权。具体以各 wheel/package 内 `METADATA`/`package.json` 的 license 字段与发行方仓库为准。
- `wheelhouse/` 是上述 Python 依赖为 Python 3.13 / win_amd64 下载的原始 wheel（29 个，未修改），每个 wheel 内保留其许可证元数据。`washkit/backend/requirements.txt` 与 `washkit/frontend/package.json` 固定版本；`package-lock.json` 按 `.gitignore` 不入库。
- 运行环境本身（CPython 3.13.14、Node.js 22.23.4、PostgreSQL 17.6）不在本仓库再分发；仅按用户环境安装/启动。Node.js 许可证 MIT，npm 为 Artistic-2.0，PostgreSQL 为 PostgreSQL License，Python 为 PSF-2.0。

## 2. 数据来源与合成方式

- 数据完全由 `washkit/backend/app/seed_wash.py` 在固定 `SEED=20261229` 下程序生成，未使用真实门店、真实车主、真实手机号、真实车牌或真实消费/退款记录。
- 门店名（“澄光洗车·*”）、城市/地址、用户昵称、手机号（`0000000xxxx` 形态的合成号码）、车牌（随机省份简称 + 字母 + 5 位字母数字，仅校验唯一性）、车型、次卡、预约、流水与退款单全部为合成；如与现实实体偶然同名同号，纯属随机巧合，不代表真实主体，不携带任何真实个人信息。
- 固定数据量：12 家门店（A/B/C 三个等级）、4 种车型、500 个用户、600 辆车、2000 张次卡、9000 条预约、1200 条退款单。门店 ID、车型 ID、卡 ID 的分桶与含义见 `TASK.md` §2。
- 数据生成不调用任何外部服务、不使用第三方付费数据、不包含真实支付通道或车牌识别数据。

## 3. 授权范围

- 本任务交付的原创代码、题面、轨迹、verifier、seed 数据与证据由本账号（Aling）为买家/平台制作；授权覆盖用于 AI 模型训练、评测、改写与再加工，以及与本题包验收相关的内部演示与复现。
- 开源依赖按其各自许可证使用；本项目未修改依赖源码，仅在运行时/构建时调用。分发本仓库时请保留 wheel 内许可证与 `package.json` 元数据；如需再分发 Node/Python/PostgreSQL 运行时，请另行遵循其各自许可证。
- 原始中标 bid 与平台问题描述要求“来源可追溯，授权覆盖 AI 模型训练与评测并允许改写加工；不得含真实生产数据、有效凭证、个人隐私或无权对外交付的第三方内容”。本包不含凭证/真实生产数据/个人隐私；所有素材可追溯到本仓库代码与固定 seed。
- 如后续引入外部素材或第三方代码，请在本文件补充来源、许可证与授权链；当前没有此类外部素材。
