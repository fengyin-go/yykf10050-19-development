# 合同审查台

本地NLP模型根据合同条款段落判断风险级别与缺失条款，展示判断依据并将模糊条款交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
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
| 合同登记 | `contract` | 合同 | 合同编号、合同名称、签约主体 |
| 条款抽取 | `clause` | 条款 | 条款编号、条款内容、条款分类 |
| 风险模型 | `risk_model` | 风险模型 | 模型版本、训练样本、准确率值 |
| 风险评估 | `risk_result` | 风险评估 | 评估编号、条款编号、风险等级 |
| 人工复核 | `review` | 人工复核 | 复核编号、原评估结果、复核意见 |
| 条款模板 | `template` | 条款模板 | 模板名称、条款分类、标准表述 |
| 缺失条款 | `gap` | 缺失条款 | 合同编号、缺失类型、影响程度 |
| 签约主体 | `party` | 签约主体 | 主体名称、信用等级、历史纠纷 |
| 期限管理 | `deadline` | 期限 | 期限编号、起算日期、截止日期 |
| 修订记录 | `amendment` | 修订记录 | 修订编号、修订内容、修订原因 |
| 关键词库 | `keyword` | 关键词 | 关键词、风险权重、匹配模式 |
| 训练样本 | `train_data` | 训练样本 | 样本编号、条款原文、标注结果 |
| 版本比对 | `compare` | 版本比对 | 比对编号、源版本号、目标版本 |
| 法规库 | `statute` | 法规 | 法规编号、法规名称、发布单位 |
| 纠错反馈 | `feedback` | 纠错 | 纠错编号、原预测项、正确结果 |
| 义务矩阵 | `obligation` | 义务矩阵 | 义务编号、责任主体、义务内容 |
| 违约金条款 | `penalty` | 违约金 | 条款编号、触发条件、计算方式 |
| 历史合同 | `history` | 历史合同 | 合同编号、合同摘要、履行状态 |
| 批量审核 | `batch` | 批量审核 | 批次编号、合同数量、审核进度 |
| 审核报告 | `report` | 审核报告 | 报告编号、合同编号、风险汇总 |
| 复核领取 | `review_claim` | 复核领取 | 领取编号、复核范围、评估编号、经办人 |
| 复核人员 | `reviewer` | 复核人员 | 姓名、确认资格、所属团队 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 复核领取

人工复核缺少按风险证据和办理紧急程度定位条款的查询，风险评估页可以按
`合同编号 / 风险等级 / 风险证据 / 确认状态 / 复核范围` 筛选评估依据，勾选后点
「带入复核办理」，选中的合同、条款和评估依据会原样写入复核单，不会在办理时改换成别的合同。

- `GET /api/review_claim/candidates`：评估依据候选，每行带 `kind=评估依据` 与 `领取状态`，
  等候领用和已经领用可以分开查询；`risk_result`、`review` 的列表同样带 `kind`。
- `GET /api/review_claim/candidates/summary`：等候领用 / 已经领用计数。
- `POST /api/review_claim/claims`：`{values:{items:[{合同编号,条款编号,评估编号}],经办人,复核意见}}`。
  领取在同一个写事务里完成校验与写单：并发提交同一份评估依据只生效一次，旧领用到期后
  若候选已被另一名法务申请，续领直接报冲突。
- `POST /api/review_claim/claims/{id}/actions`：`续领` / `到期续领` / `在途延长` / `交签字` / `撤回领取`。
  `交签字` 会校验签字人的确认资格，未取得资格的人保留候选原合同与条款定位。
- 已在风险评估中确认的评估依据不再出现在候选中，重开旧筛选也不会复活。
