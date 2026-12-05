"""人工复核领域服务：核对原评估结果之前，先按风险证据和办理紧急程度定位条款。

复核领取写入的复核单带有合同、条款、评估依据和紧急程度；列表支持按这些字段和
复核范围筛选，结果里 `kind` 区分「人工复核」，`领取状态` 区分等候领用与已经领用。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.review_claim import CLAIM_MODULE, CLAIM_WAITING
from app.store import store

URGENCY_ORDER = ("紧急", "普通", "缓办")


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    ENTITY_KIND = "人工复核"
    OPERATION_TERM = "复核确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "复核编号", "原评估结果", "复核意见", "最终结论", "负责人", "附注",
        "合同编号", "条款编号", "评估编号", "风险证据", "办理紧急程度",
    ]
    LIST_FILTERS = [
        "复核编号", "合同编号", "条款编号", "评估编号", "风险证据",
        "办理紧急程度", "负责人", "附注", "复核范围",
    ]
    REQUIRED_FIELDS = ["复核编号", "原评估结果", "复核意见"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"复核确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    CLAIM_STATUS_FIELD = "领取状态"
    CLAIM_SCOPE_FIELD = "复核范围"

    def claim_status(self, row: dict[str, Any]) -> str:
        """复核单是否已经领用：以领取记录为准确认，而不是依赖快照字段。"""
        claim_id = row.get("领取编号")
        if claim_id:
            claim = next(
                (item for item in store.rows(CLAIM_MODULE)
                 if item.get("领取编号") == claim_id),
                None,
            )
            if claim is not None and claim.get("状态") in ("已领用", "在途延长", "已签字", "已续领"):
                return self.CLAIM_TAKEN
        return row.get("领取状态") or CLAIM_WAITING

    def filter_rows(self, rows, filters):
        for field, expected in filters.items():
            if field == "办理紧急程度":
                wanted = {value.strip() for value in expected.split(",") if value.strip()}
                rows = [row for row in rows if str(row.get("办理紧急程度", "")) in wanted]
            elif field == "领取状态":
                rows = [row for row in rows if self.claim_status(row) == expected]
            elif field == self.CLAIM_SCOPE_FIELD:
                rows = [
                    row for row in rows
                    if _in_scope(row, expected)
                ]
            elif field in self.LIST_FILTERS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        # 未领用（等待领用）的复核单排在前面，紧急程度高的再靠前
        rows.sort(key=lambda row: (
            self.claim_status(row) != CLAIM_WAITING,
            _urgency_rank(row.get("办理紧急程度")),
        ))
        return rows

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is not None:
            entry["领取状态"] = self.claim_status(entry)
        return entry

    def after_action(self, entry, action):
        if action == "撤回记录":
            # 复核撤回后释放领取记录，候选重新回到等候领用
            for claim in store.rows(CLAIM_MODULE):
                if claim.get("复核单") == entry.get("复核编号"):
                    claim["状态"] = "已撤回"
                    claim["提交结果"] = "已撤回"


def _in_scope(row: dict[str, Any], scope: str) -> bool:
    """复核范围写成「合同｜等级风险｜确认状态」；按合同和条款定位，不跨合同匹配。"""
    parts = [part.strip() for part in scope.split("｜")]
    contract = parts[0]
    if contract and str(row.get("合同编号", "")) != contract:
        return False
    if len(parts) > 1 and parts[1]:
        level = parts[1].replace("风险", "").strip()
        evidence = _evidence_level(row)
        if level and evidence != level:
            return False
    return True


def _evidence_level(row: dict[str, Any]) -> str:
    evidence = next(
        (item for item in store.rows("risk_result")
         if str(item.get("评估编号")) == str(row.get("评估编号"))),
        None,
    )
    return str(evidence.get("风险等级", "")) if evidence else ""


def _urgency_rank(value: Any) -> int:
    try:
        return URGENCY_ORDER.index(str(value))
    except ValueError:
        return len(URGENCY_ORDER)
