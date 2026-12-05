"""复核领取：把风险评估里选中的评估依据直接带进人工复核办理。

一次领取只在同一个写事务里完成：核对经办人确认资格 → 复核选中条款定位 → 写复核单与领取记录。
候选在事务内实时判定，因此并发提交同一份评估依据时只有一个办理生效；旧领用到期后的续领
若遇到别的法务已抢先领用，会在返回之前直接报冲突，绝不悄悄换成另一份合同。
"""
from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

CLAIM_MODULE = "review_claim"
EVIDENCE_MODULE = "risk_result"
REVIEW_MODULE = "review"
REVIEWER_MODULE = "reviewer"

ACTIVE_CLAIM_STATES = ("已领用", "在途延长", "已签字")
CLAIM_WAITING = "等候领用"
CLAIM_TAKEN = "已经领用"
CLAIM_UNAVAILABLE = "不可领用"
QUALIFIED = "已取得确认资格"


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def _plus_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((_int(row.get("id")) for row in rows), default=0) + 1


def _active_claims(claims: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """同一候选的当前有效领取；已到期/已撤回的不再占用候选。"""
    return {
        str(row.get("评估编号")): row
        for row in claims
        if row.get("状态") in ACTIVE_CLAIM_STATES
    }


def claim_state_for(
    evidence: dict[str, Any], claims: list[dict[str, Any]] | None = None
) -> tuple[str, dict[str, Any] | None]:
    """候选项的领取状态：已经领用 / 等候领用 / 不可领用（评估已确认）。"""
    claims = store.rows(CLAIM_MODULE) if claims is None else claims
    if evidence.get("status") == "已确认":
        return CLAIM_UNAVAILABLE, None
    claim = _active_claims(claims).get(str(evidence.get("评估编号")))
    if claim is not None:
        return CLAIM_TAKEN, claim
    return CLAIM_WAITING, None


def qualified_reviewers() -> list[str]:
    return [
        str(row.get("姓名"))
        for row in store.rows(REVIEWER_MODULE)
        if row.get("确认资格") == QUALIFIED
    ]


def reviewer_of(name: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(REVIEWER_MODULE) if row.get("姓名") == name), None
    )


def scope_label(contract: str, level: str, confirmed: str) -> str:
    return f"{contract}｜{level}风险｜{confirmed}"


def urgency_of(level: str) -> str:
    return {"高": "紧急", "中": "普通", "低": "缓办"}.get(level, "普通")


def _selection(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "合同编号": str(item.get("合同编号") or ""),
        "条款编号": str(item.get("条款编号") or ""),
        "评估编号": str(item.get("评估编号") or item.get("评估依据") or ""),
    }


def _rejected(
    message: str, selection: list[dict[str, Any]], reason: str = ""
) -> tuple[dict[str, Any] | None, str]:
    first = selection[0] if selection else {}
    entry = {
        "kind": "复核领取",
        "提交结果": "未生效",
        "ok": False,
        "合同编号": first.get("合同编号", ""),
        "条款编号": first.get("条款编号", ""),
        "评估编号": first.get("评估编号", ""),
        "选择": selection,
        "冲突原因": reason or message,
    }
    return entry, message


class ReviewClaimService:
    """复核领取办理服务，供专用路由调用。"""

    MODULE = CLAIM_MODULE

    # ---- 查询 ----

    def _candidates(
        self, filters: dict[str, str] | None = None, claims: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        filters = {key: value for key, value in (filters or {}).items() if value}
        claims = store.rows(CLAIM_MODULE) if claims is None else claims
        signers = qualified_reviewers()
        rows: list[dict[str, Any]] = []
        for evidence in store.rows(EVIDENCE_MODULE):
            if evidence.get("status") == "已撤回":
                continue
            state, claim = claim_state_for(evidence, claims)
            if state == CLAIM_UNAVAILABLE:
                # 已确认的评估不再产生可领用候选，重开旧筛选也不会复活
                continue
            contract = str(evidence.get("合同编号") or "")
            level = str(evidence.get("风险等级") or "")
            confirmed = "已确认" if evidence.get("status") == "已确认" else "未确认"
            candidates = {
                "id": evidence.get("id"),
                "status": evidence.get("status"),
                "kind": "评估依据",
                "合同编号": contract,
                "条款编号": evidence.get("条款编号"),
                "评估编号": evidence.get("评估编号"),
                "评估依据": evidence.get("评估编号"),
                "原评估结果": evidence.get("评估编号"),
                "风险等级": level,
                "风险证据": evidence.get("风险证据"),
                "办理紧急程度": urgency_of(level),
                "确认状态": confirmed,
                "复核范围": scope_label(contract, level, confirmed),
                "领取状态": state,
                "等待领用": state == CLAIM_WAITING,
                "领取编号": None if claim is None else claim.get("领取编号"),
                "经办人": None if claim is None else claim.get("经办人"),
                "签字人": None if claim is None else claim.get("签字人"),
                "办理状态": None if claim is None else claim.get("状态"),
                "可签字人": signers,
            }
            rows.append(candidates)
        for field, expected in filters.items():
            if field == "风险等级":
                wanted = {value.strip() for value in expected.split(",") if value.strip()}
                rows = [row for row in rows if row.get("风险等级") in wanted]
            elif field == "领取状态":
                rows = [row for row in rows if row.get("领取状态") == expected]
            elif field == "确认状态":
                if expected in ("未确认", "已确认"):
                    rows = [row for row in rows if row.get("确认状态") == expected]
            elif field in ("合同编号", "条款编号", "评估编号", "风险证据", "经办人", "复核范围"):
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        return rows

    def candidates(
        self, *, filters: dict[str, str] | None = None, page: int = 1, size: int = 20
    ) -> tuple[list[dict[str, Any]], int]:
        rows = self._candidates(filters)
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def summary(self, filters: dict[str, str] | None = None) -> dict[str, Any]:
        rows = self._candidates(filters)
        return {
            "total": len(rows),
            CLAIM_WAITING: sum(1 for row in rows if row["领取状态"] == CLAIM_WAITING),
            CLAIM_TAKEN: sum(1 for row in rows if row["领取状态"] == CLAIM_TAKEN),
        }

    def claims(
        self, *, filters: dict[str, str] | None = None, page: int = 1, size: int = 20
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(CLAIM_MODULE))
        for field, expected in (filters or {}).items():
            if expected:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        rows = [
            {**row, "可签字人": self._signers_for_claim(row)} if row.get("状态") in ("已领用", "在途延长") else row
            for row in rows
        ]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_claim(self, claim_id: int) -> dict[str, Any] | None:
        return next(
            (dict(row) for row in store.rows(CLAIM_MODULE) if _int(row.get("id")) == claim_id),
            None,
        )

    # ---- 办理 ----

    def submit(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """按选中范围直接办理复核领取；校验、写复核单和领取记录都在一个事务里。"""
        raw_items = payload.get("items") or []
        if not raw_items:
            raw_items = [{
                "合同编号": payload.get("合同编号"),
                "条款编号": payload.get("条款编号"),
                "评估编号": payload.get("评估编号") or payload.get("评估依据"),
            }]
        selection = [_selection(item) for item in raw_items]
        operator = str(payload.get("经办人") or "").strip()
        remark = str(payload.get("复核意见") or payload.get("remark") or "").strip()
        scope = str(payload.get("复核范围") or "").strip()
        if not selection:
            return None, "缺少选中的条款范围，无法办理复核领取"
        if not operator:
            return _rejected("缺少经办人，无法办理复核领取", selection)
        for item in selection:
            if not item["评估编号"]:
                return _rejected("选中的条款缺少评估依据，无法办理复核领取", selection)

        with store.edit(CLAIM_MODULE, EVIDENCE_MODULE, REVIEW_MODULE, REVIEWER_MODULE):
            person = reviewer_of(operator)
            if person is None or person.get("确认资格") != QUALIFIED:
                return _rejected(
                    f"{operator} 未取得确认资格，不能办理复核领取；继续保留其选中的原合同 {selection[0]['合同编号']} 与条款 {selection[0]['条款编号']}",
                    selection,
                    "未取得确认资格",
                )
            evidence_rows = store.rows(EVIDENCE_MODULE)
            active = _active_claims(store.rows(CLAIM_MODULE))
            prepared: list[dict[str, Any]] = []
            for item in selection:
                evidence = next(
                    (row for row in evidence_rows if str(row.get("评估编号")) == item["评估编号"]),
                    None,
                )
                if evidence is None:
                    return _rejected(
                        f"选中的评估依据 {item['评估编号']} 已不在当前筛选范围，不会擅自改成另一份合同的判断",
                        selection, "评估依据已过期",
                    )
                if (
                    str(evidence.get("合同编号") or "") != item["合同编号"]
                    or str(evidence.get("条款编号") or "") != item["条款编号"]
                ):
                    return _rejected(
                        f"选中的条款定位已变化（原合同 {item['合同编号']} / 条款 {item['条款编号']}），不会擅自改成另一份合同",
                        selection, "条款定位已变化",
                    )
                if evidence.get("status") == "已确认":
                    return _rejected(
                        f"评估依据 {item['评估编号']} 已确认，旧筛选不再产生可领用候选，本次领取未生效",
                        selection, "评估已确认",
                    )
                if evidence.get("status") == "已撤回":
                    return _rejected(
                        f"评估依据 {item['评估编号']} 已撤回，不能领用", selection, "评估已撤回"
                    )
                holder = active.get(item["评估编号"])
                if holder is not None:
                    return _rejected(
                        f"候选 {item['评估编号']} 已被 {holder.get('经办人')} 领用，本次领取未生效",
                        selection, "候选已被领用",
                    )
                prepared.append(evidence)

            created_reviews: list[dict[str, Any]] = []
            created_claims: list[dict[str, Any]] = []
            for evidence in prepared:
                review_row, claim_row = self._create_pair(
                    evidence, scope, operator, remark, renew_from=""
                )
                created_reviews.append(review_row)
                created_claims.append(claim_row)
            first_review = created_reviews[0]
            entry = {
                "kind": "复核领取",
                "复核范围": first_review["复核范围"],
                "合同编号": first_review["合同编号"],
                "条款编号": first_review["条款编号"],
                "评估编号": first_review["评估编号"],
                "复核编号": first_review["复核编号"],
                "领取编号": first_review["领取编号"],
                "复核单": [
                    {key: row[key] for key in ("复核编号", "合同编号", "条款编号", "评估编号", "领取编号")}
                    for row in created_reviews
                ],
                "领取": [
                    {key: row[key] for key in ("领取编号", "合同编号", "条款编号", "评估编号", "经办人", "状态", "到期日期")}
                    for row in created_claims
                ],
                "领取状态": CLAIM_TAKEN,
                "提交结果": "已生效",
                "ok": True,
            }
            return entry, (
                f"复核领取已生效：复核单 {first_review['复核编号']} 落在原合同 {first_review['合同编号']} / "
                f"条款 {first_review['条款编号']} / 评估 {first_review['评估编号']}"
            )

    def action(
        self, claim_id: int, action: str, payload: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        payload = payload or {}
        if action == "续领":
            return self._renew(claim_id, payload)
        if action == "到期续领":
            return self._renew(claim_id, payload, expire_first=True)
        if action == "在途延长":
            return self._extend(claim_id, payload)
        if action == "交签字":
            return self._handoff(claim_id, payload)
        if action == "撤回领取":
            return self._revoke(claim_id)
        return None, f"动作「{action}」不属于复核领取可执行范围"

    def _find_claim(self, claim_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(CLAIM_MODULE) if _int(row.get("id")) == claim_id),
            None,
        )

    def _renew(
        self, claim_id: int, payload: dict[str, Any], expire_first: bool = False
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(CLAIM_MODULE, EVIDENCE_MODULE, REVIEW_MODULE, REVIEWER_MODULE):
            claim = self._find_claim(claim_id)
            if claim is None:
                return None, f"复核领取 {claim_id} 不存在或已归档"
            target = {key: claim.get(key, "") for key in ("合同编号", "条款编号", "评估编号")}
            if expire_first:
                claim["状态"] = "已到期"
            if claim.get("状态") != "已到期":
                return _rejected(
                    f"领取 {claim.get('领取编号')} 未到期，不能发出续领", [target], "领取未到期"
                )
            active = _active_claims(store.rows(CLAIM_MODULE))
            holder = active.get(str(claim.get("评估编号")))
            if holder is not None and holder.get("id") != claim.get("id"):
                return _rejected(
                    f"旧领用到期时，候选 {claim.get('评估编号')} 已被另一名法务 {holder.get('经办人')} 申请，续领与并发办理冲突，未生效",
                    [target], "候选已被另一名法务领用",
                )
            evidence = next(
                (row for row in store.rows(EVIDENCE_MODULE)
                 if str(row.get("评估编号")) == str(claim.get("评估编号"))),
                None,
            )
            if evidence is None or evidence.get("status") in ("已确认", "已撤回"):
                return _rejected(
                    f"候选 {claim.get('评估编号')} 已失效，续领不会替换成另一份合同",
                    [target], "候选已失效",
                )
            operator = str(payload.get("经办人") or claim.get("经办人") or "").strip()
            person = reviewer_of(operator)
            if person is None or person.get("确认资格") != QUALIFIED:
                return _rejected(
                    f"{operator} 未取得确认资格，续领未生效；保留原合同 {target['合同编号']} 与条款 {target['条款编号']}",
                    [target], "未取得确认资格",
                )
            claim["状态"] = "已续领"
            claim["提交结果"] = "已续领"
            review_row, claim_row = self._create_pair(
                evidence, claim.get("复核范围", ""), operator,
                str(payload.get("复核意见") or ""), renew_from=claim.get("领取编号", ""),
            )
            return {
                "kind": "复核领取",
                "合同编号": target["合同编号"],
                "条款编号": target["条款编号"],
                "评估编号": target["评估编号"],
                "领取编号": claim_row["领取编号"],
                "复核编号": review_row["复核编号"],
                "状态": claim_row["状态"],
                "提交结果": "已续领",
                "ok": True,
            }, f"旧领取 {claim.get('领取编号')} 已到期，续领 {claim_row['领取编号']} 仍落在原评估 {target['评估编号']}"

    def _extend(self, claim_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        with store.edit(CLAIM_MODULE, EVIDENCE_MODULE, REVIEW_MODULE):
            claim = self._find_claim(claim_id)
            if claim is None:
                return None, f"复核领取 {claim_id} 不存在或已归档"
            target = {key: claim.get(key, "") for key in ("合同编号", "条款编号", "评估编号")}
            if claim.get("状态") not in ("已领用", "在途延长"):
                return _rejected(
                    f"领取 {claim.get('领取编号')} 当前为 {claim.get('状态')}，不能做在途延长",
                    [target], "领取状态不允许延长",
                )
            claim["状态"] = "在途延长"
            claim["到期日期"] = _plus_days(7)
            claim["提交结果"] = "已延长"
            return {
                "kind": "复核领取",
                "合同编号": target["合同编号"],
                "条款编号": target["条款编号"],
                "评估编号": target["评估编号"],
                "领取编号": claim.get("领取编号"),
                "状态": claim["状态"],
                "到期日期": claim["到期日期"],
                "可签字人": self._signers_for_claim(claim),
                "提交结果": "已延长",
                "ok": True,
            }, f"领取 {claim['领取编号']} 已登记在途延长，候选仍占用评估 {target['评估编号']}"

    def _handoff(self, claim_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        with store.edit(CLAIM_MODULE, REVIEWER_MODULE, REVIEW_MODULE):
            claim = self._find_claim(claim_id)
            if claim is None:
                return None, f"复核领取 {claim_id} 不存在或已归档"
            target = {key: claim.get(key, "") for key in ("合同编号", "条款编号", "评估编号")}
            signer = str(payload.get("签字人") or "").strip()
            if not signer:
                return _rejected(
                    f"领取 {claim.get('领取编号')} 缺少签字人；候选实际可交给：{'、'.join(self._signers_for_claim(claim))}",
                    [target], "缺少签字人",
                )
            person = reviewer_of(signer)
            if person is None or person.get("确认资格") != QUALIFIED:
                return _rejected(
                    f"{signer} 未取得确认资格，不能签字；候选继续保留原合同 {target['合同编号']} 与条款 {target['条款编号']} 的定位",
                    [target], "未取得确认资格",
                )
            if claim.get("状态") not in ("已领用", "在途延长"):
                return _rejected(
                    f"领取 {claim.get('领取编号')} 当前为 {claim.get('状态')}，不能交给 {signer} 签字",
                    [target], "领取状态不允许签字",
                )
            claim["签字人"] = signer
            claim["状态"] = "已签字"
            claim["提交结果"] = "已交签字"
            for review in store.rows(REVIEW_MODULE):
                if review.get("领取编号") == claim.get("领取编号"):
                    review["签字人"] = signer
            return {
                "kind": "复核领取",
                "合同编号": target["合同编号"],
                "条款编号": target["条款编号"],
                "评估编号": target["评估编号"],
                "领取编号": claim.get("领取编号"),
                "签字人": signer,
                "状态": "已签字",
                "提交结果": "已交签字",
                "ok": True,
            }, f"领取 {claim['领取编号']} 已交给 {signer} 签字"

    def _revoke(self, claim_id: int) -> tuple[dict[str, Any] | None, str]:
        with store.edit(CLAIM_MODULE, REVIEW_MODULE):
            claim = self._find_claim(claim_id)
            if claim is None:
                return None, f"复核领取 {claim_id} 不存在或已归档"
            claim["状态"] = "已撤回"
            claim["提交结果"] = "已撤回"
            for review in store.rows(REVIEW_MODULE):
                if review.get("领取编号") == claim.get("领取编号"):
                    review["领取状态"] = CLAIM_WAITING
            return {
                "kind": "复核领取",
                "领取编号": claim.get("领取编号"),
                "评估编号": claim.get("评估编号"),
                "状态": "已撤回",
                "提交结果": "已撤回",
                "ok": True,
            }, f"领取 {claim.get('领取编号')} 已撤回，候选恢复等候领用"

    def _signers_for_claim(self, claim: dict[str, Any]) -> list[str]:
        return [name for name in qualified_reviewers() if name != claim.get("经办人")]

    def _create_pair(
        self,
        evidence: dict[str, Any],
        scope: str,
        operator: str,
        remark: str,
        renew_from: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        contract = str(evidence.get("合同编号") or "")
        clause = str(evidence.get("条款编号") or "")
        level = str(evidence.get("风险等级") or "")
        confirmed = "已确认" if evidence.get("status") == "已确认" else "未确认"
        item_scope = scope or scope_label(contract, level, confirmed)
        review_id = _next_id(store.rows(REVIEW_MODULE))
        review_row = {
            "id": review_id,
            "status": "草稿",
            "pending": True,
            "abnormal": False,
            "复核编号": f"RF-{review_id:04d}",
            "合同编号": contract,
            "条款编号": clause,
            "评估编号": evidence.get("评估编号"),
            "原评估结果": evidence.get("评估编号"),
            "风险证据": evidence.get("风险证据", ""),
            "办理紧急程度": urgency_of(level),
            "复核范围": item_scope,
            "复核意见": remark,
            "最终结论": "",
            "领取状态": CLAIM_TAKEN,
            "领取编号": "",
            "负责人": operator,
            "附注": "",
        }
        store.rows(REVIEW_MODULE).append(review_row)
        claim_id = _next_id(store.rows(CLAIM_MODULE))
        claim_row = {
            "id": claim_id,
            "status": "已领用",
            "pending": True,
            "abnormal": False,
            "领取编号": f"CLM-{claim_id:04d}",
            "复核范围": item_scope,
            "合同编号": contract,
            "条款编号": clause,
            "评估编号": evidence.get("评估编号"),
            "风险证据": evidence.get("风险证据", ""),
            "经办人": operator,
            "签字人": "",
            "领取状态": CLAIM_TAKEN,
            "状态": "已领用",
            "到期日期": _plus_days(3),
            "续领自": renew_from,
            "复核单": review_row["复核编号"],
            "提交结果": "已生效",
            "创建时间": _now(),
        }
        store.rows(CLAIM_MODULE).append(claim_row)
        review_row["领取编号"] = claim_row["领取编号"]
        return review_row, claim_row


class ClaimRecordService(BaseModuleService):
    """复核领取记录的列表服务，让通用资源接口也能看到办理状态。"""

    MODULE = CLAIM_MODULE
    ENTITY = "复核领取"
    ENTITY_KIND = "复核领取"
    LIST_FIELDS = [
        "领取编号", "复核范围", "合同编号", "条款编号", "评估编号",
        "风险证据", "经办人", "签字人", "状态", "续领自", "复核单",
        "到期日期", "提交结果", "创建时间",
    ]
    REQUIRED_FIELDS = ["领取编号", "评估编号", "经办人"]
    STATUS_ORDER = ["等候领用", "已领用", "在途延长", "已到期", "已续领", "已签字", "已撤回"]
    ACTION_RULES = {"撤回领取": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回领取"]


claim_service = ReviewClaimService()
