# 实验记录协作台

实验室人员协同管理实验方案、试剂配制批次和观测记录，按项目归属核对实验结论。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/ReagentCheckView.vue   试剂批次对照单专属页面
│   ├── src/data/modules.ts              业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/reagent_check.py  对照单导入/核验/领用专属接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/reagent_check.py  批次对照、有效期冲突与标定领用
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 实验项目 | `project` | 实验项目 | 项目名称、立项日期、研究目标 |
| 实验方案 | `protocol` | 实验方案 | 方案编号、方案版本、适用范围 |
| 试剂配制 | `reagent` | 试剂配制 | 试剂名称、配制日期、批次编号 |
| 试剂批次对照单 | `reagent_check`（页面路由 `/reagent-check`） | 对照来源/对照登记行/核验记录/标定领用 | 批次编号、瓶身号、有效期限、交接证据 |
| 样本登记 | `sample` | 样本 | 样本编号、样本类型、采集日期 |
| 观测记录 | `observation` | 观测记录 | 观测时间、观测指标、测量数值 |
| 仪器校准 | `instrument` | 仪器校准 | 仪器名称、校准日期、校准结果 |
| 实验结论 | `conclusion` | 实验结论 | 结论编号、关联方案、结论摘要 |
| 偏差记录 | `deviation` | 偏差记录 | 偏差描述、发现时间、影响评估 |
| 温控日志 | `temperature` | 温控日志 | 记录时间、设定温度、实际温度 |
| 耗材领用 | `consumable` | 耗材领用 | 耗材名称、领用数量、领用日期 |
| 标本制作 | `specimen` | 标本制作 | 标本编号、来源样本、制作方法 |
| 培养监测 | `culture` | 培养监测 | 培养基批号、接种日期、生长状态 |
| 灭菌记录 | `sterilization` | 灭菌记录 | 灭菌方法、灭菌温度、持续时间 |
| 溶液标定 | `solution` | 溶液标定 | 溶液名称、标定日期、标定浓度、领用编号、瓶身号、原表行号 |
| 检测方法 | `method` | 检测方法 | 方法编号、方法来源、适用范围 |
| 方法验证 | `validation` | 方法验证 | 验证方法、验证参数、回收率值 |
| 废液处理 | `waste` | 废液处理 | 废液类型、产生日期、处理方式 |
| 安全巡检 | `safety` | 安全巡检 | 巡检日期、巡检区域、隐患描述 |
| 标准物质 | `reference` | 标准物质 | 物质名称、证书编号、定值日期 |
| 同行评审 | `review` | 同行评审 | 评审编号、评审意见、评审日期 |

## 试剂批次对照单（台账合并导入前置环节）

试剂配制本身不做台账合并导入，交接原表统一从「试剂批次对照单」（左侧导航 `/reagent-check`）导入，
后端逻辑在 `app/services/reagent_check.py`，路由前缀 `/api/reagent-check`。

原表为 UTF-8 CSV，必需列：`试剂名称、批次编号、瓶身号、有效期限、交接班次、原表行号`。

- **去重**：整表按内容指纹识别，同一原表上传两次只生成一个对照来源；
  同号且登记一致（试剂/批次/瓶身号/有效期全一致）的行重复导入只记一次。
- **有效期冲突**：同一批次出现两种有效期时，两笔登记各自保留、逐笔标记冲突，并生成一条核验记录
  并列两笔交接证据（班次、原表行号、瓶身号、有效期、来源）。系统不静默把任一行解释为统一可领批次，
  审批员的「核验结论」只作留痕，冲突不因此消失。
- **标定领用清单**：标定员按瓶身登记领取；冲突批次的领用在提交确认时必须写明实际采用的交接证据
  （来源编号或原表行号），且证据必须与本瓶身登记一致，不能换到另一个批次。确认时留存领件实际资格
  快照（在效状态、登记状态、冲突标记）。退回补证按原领件资料留痕，前次确认日期与用量可回查。
- **溶液标定追溯**：溶液标定登记时填写领用编号，后端自动回填原表行号、瓶身号、有效期限、核验编号与
  采用依据；标定确认强制校验领用已确认且在效、溯源字段未被替换。已确认标定即使在领用退回后仍保留
  完整溯源链。

| 接口 | 说明 |
| --- | --- |
| `POST /api/reagent-check/import?filename=` | 导入 CSV 原文（`text/csv`）或 JSON `{filename, rows}` |
| `GET /api/reagent-check/records/{source\|entry\|check\|claim}` | 四类记录分页查询，支持字段与 `status` 过滤 |
| `POST /api/reagent-check/claims` | 按对照登记行领取（entry_id、receiver、usage） |
| `POST /api/reagent-check/claims/{id}/confirm` | 提交确认；冲突批次 evidence_source 必填 |
| `POST /api/reagent-check/claims/{id}/return` | 退回补证，原领件资料留痕 |
| `POST /api/reagent-check/claims/{id}/supplement` | 按原领件资料补证后重新办理，须再次确认采用依据 |
| `POST /api/reagent-check/checks/{id}/review` | 审批员登记核验结论 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
