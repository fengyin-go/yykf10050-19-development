"""风险评估领域服务：评估依据的查询与确认。

每条评估依据都带合同编号、条款编号和风险证据，查询结果里以「评估依据」区分于「合同」；
`复核范围` 筛选因子是给人工复核领取用的，按合同 + 条款定位，超出范围不会替换成别的合同。
已确认的评估不再出现在可领用候选中，即使重开旧筛选也不会复活。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService

CONFIRMED = "已确认"


def claim_scope(row: dict[str, Any]) -> dict[str, str]:
    """评估依据对应的复核定位：合同 + 条款，不随筛选范围变化。"""
    return {
        "合同编号": str(row.get("合同编号") or ""),
        "条款编号": str(row.get("条款编号") or ""),
    }


class RiskResultService(BaseModuleService):
    MODULE = "risk_result"
    ENTITY = "风险评估"
    ENTITY_KIND = "评估依据"
    OPERATION_TERM = "评估确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "评估编号", "条款编号", "合同编号", "风险等级", "风险证据",
        "置信度值", "负责人", "附注",
    ]
    LIST_FILTERS = ["评估编号", "条款编号", "合同编号", "风险等级", "风险证据", "确认状态"]
    REQUIRED_FIELDS = ["评估编号", "条款编号", "风险等级"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"评估确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    CLAIM_SCOPE_FIELD = "复核范围"

    @staticmethod
    def claim_scope(row: dict[str, Any]) -> dict[str, str]:
        return claim_scope(row)

    def kind(self) -> str:
        return self.ENTITY_KIND

    def filter_rows(self, rows, filters):
        for field, expected in filters.items():
            if field == "风险等级":
                # 多选：未确认的高风险用「高」即可，逗号分隔可以继续叠加
                wanted = {value.strip() for value in expected.split(",") if value.strip()}
                rows = [row for row in rows if str(row.get("风险等级", "")) in wanted]
            elif field == "确认状态":
                if expected == "已确认":
                    rows = [row for row in rows if row.get("status") == CONFIRMED]
                elif expected == "未确认":
                    rows = [row for row in rows if row.get("status") != CONFIRMED]
            elif field == self.CLAIM_SCOPE_FIELD:
                rows = self._filter_claim_scope(rows, expected)
            elif field in self.LIST_FILTERS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        return rows

    def _filter_claim_scope(self, rows, expected):
        """复核范围只用于定位：支持「合同/条款」或「合同｜等级风险｜确认状态」，不越界到别的合同。"""
        if "｜" in expected:
            contract, _, rest = expected.partition("｜")
            level = rest.partition("｜")[0].replace("风险", "").strip()
            return [
                row for row in rows
                if (not contract or str(row.get("合同编号", "")) == contract)
                and (not level or str(row.get("风险等级", "")) == level)
            ]
        contract, _, clause = expected.partition("/")
        return [
            row for row in rows
            if (not contract or str(row.get("合同编号", "")) == contract)
            and (not clause or str(row.get("条款编号", "")) == clause)
        ]
