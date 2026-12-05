"""复核办理测试：风险证据定位、筛选带入领取、并发领取与资格/定位保持。

每个用例前重置示例数据，避免用例之间互相占用候选。
"""
import threading

import pytest

from app.services import SERVICES
from app.services.review_claim import REVIEWER_MODULE, claim_service
from app.store import store


@pytest.fixture(autouse=True)
def seed():
    store.reset()


def candidates(**filters):
    items, total = claim_service.candidates(filters=filters, page=1, size=200)
    return items, total


def submit(operator, contract, clause, evidence, scope=""):
    payload = {
        "items": [{"合同编号": contract, "条款编号": clause, "评估编号": evidence}],
        "经办人": operator,
        "复核意见": f"{operator}复核",
    }
    if scope:
        payload["复核范围"] = scope
    return claim_service.submit(payload)


class TestRiskEvidenceQuery:
    def test_same_clause_name_flags_only_high_non_confirmed(self):
        items, _ = candidates(**{"风险等级": "高", "确认状态": "未确认"})
        contracts = {row["合同编号"] for row in items}
        levels = {row["风险等级"] for row in items}
        # 同一段落名在不同合同下只会命中高风险那一份，中风险合同不出现
        assert contracts == {"CONT-0001", "CONT-0004"}
        assert levels == {"高"}
        assert "CONT-0005" not in contracts
        assert all(row["确认状态"] == "未确认" for row in items)

    def test_scope_filter_keeps_contract(self):
        items, total = candidates(**{"复核范围": "CONT-0005｜中风险｜未确认"})
        assert total == 1
        assert items[0]["合同编号"] == "CONT-0005"
        assert items[0]["条款编号"] == "CLA-0501"

    def test_results_distinguish_contract_and_evidence(self):
        items, _ = candidates(page=1)
        assert all(row["kind"] == "评估依据" for row in items)
        review_items, _ = SERVICES["review"].list_entries(page=1, size=200)
        assert SERVICES["review"].kind() == "人工复核"
        assert SERVICES["review"].decorate(review_items[0])["kind"] == "人工复核"
        contract_items, _ = SERVICES["contract"].list_entries(page=1, size=5)
        assert SERVICES["contract"].kind() == "合同"

    def test_waiting_and_taken_presented_separately(self):
        summary = claim_service.summary({"risk": ""})
        items, total = candidates(**{"领取状态": "等候领用"})
        assert summary["等候领用"] == total
        assert all(row["等待领用"] for row in items)
        submit("林岚", "CONT-0004", "CLA-0401", "RISK-0401")
        taken, total = candidates(**{"领取状态": "已经领用"})
        assert total == 1
        assert taken[0]["评估编号"] == "RISK-0401"
        waiting, total = candidates(**{"领取状态": "等候领用"})
        assert "RISK-0401" not in {row["评估编号"] for row in waiting}


class TestClaimCarriesSelection:
    def test_claim_lands_on_original_contract_and_evidence(self):
        entry, message = submit("林岚", "CONT-0004", "CLA-0402", "RISK-0402")
        assert entry["ok"]
        assert entry["合同编号"] == "CONT-0004"
        assert entry["条款编号"] == "CLA-0402"
        assert entry["评估编号"] == "RISK-0402"
        review = next(
            row for row in store.rows("review") if row["复核编号"] == entry["复核编号"]
        )
        assert review["合同编号"] == "CONT-0004"
        assert review["条款编号"] == "CLA-0402"
        assert review["评估编号"] == "RISK-0402"
        assert review["领取状态"] == "已经领用"

    def test_stale_selection_is_not_swapped_to_another_contract(self):
        # 选中的评估编号来自 CONT-0004，却带着 CONT-0005 的定位：拒绝而不是换合同
        entry, message = submit("林岚", "CONT-0005", "CLA-0401", "RISK-0401")
        assert not entry["ok"]
        assert entry["合同编号"] == "CONT-0005"
        assert "不会擅自改成另一份合同" in message
        assert all(row["评估编号"] != "RISK-0401"
                   for row in store.rows("review_claim") if row["状态"] == "已领用")

    def test_unqualified_keeps_own_selection(self):
        entry, message = submit("许宁", "CONT-0005", "CLA-0501", "RISK-0501")
        assert not entry["ok"]
        assert entry["合同编号"] == "CONT-0005"
        assert entry["条款编号"] == "CLA-0501"
        assert "未取得确认资格" in message


class TestConcurrentClaim:
    def test_duplicate_submissions_only_once(self):
        barrier = threading.Barrier(8)
        results = []

        def run(index):
            barrier.wait()
            entry, _ = submit(
                "林岚" if index % 2 == 0 else "陈望",
                "CONT-0004", "CLA-0401", "RISK-0401",
            )
            results.append(bool(entry and entry["ok"]))

        threads = [threading.Thread(target=run, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sum(results) == 1
        assert len([row for row in store.rows("review_claim")
                    if row["评估编号"] == "RISK-0401" and row["状态"] == "已领用"]) == 1

    def test_expired_renewal_conflicts_with_other_applicant(self):
        # CLM-0001 的旧领用已在示例数据里到期；另一名法务先领走候选
        submit("陈望", "CONT-0004", "CLA-0401", "RISK-0401")
        entry, message = claim_service.action(1, "续领", {"经办人": "林岚"})
        assert not entry["ok"]
        assert "另一名法务" in message
        assert entry["评估编号"] == "RISK-0401"


class TestInFlightAndHandoff:
    def test_extension_keeps_candidate_occupied(self):
        entry, _ = submit("林岚", "CONT-0005", "CLA-0501", "RISK-0501")
        claim_id = next(row["id"] for row in store.rows("review_claim")
                        if row["评估编号"] == "RISK-0501" and row["状态"] == "已领用")
        extended, _ = claim_service.action(claim_id, "在途延长", {})
        assert extended["ok"]
        duplicate, message = submit("陈望", "CONT-0005", "CLA-0501", "RISK-0501")
        assert not duplicate["ok"]
        assert "已被" in message

    def test_handoff_requires_qualified_signer(self):
        entry, _ = submit("林岚", "CONT-0005", "CLA-0501", "RISK-0501")
        claim_id = next(row["id"] for row in store.rows("review_claim")
                        if row["评估编号"] == "RISK-0501" and row["状态"] == "已领用")
        signers = claim_service.action(claim_id, "在途延长", {})[0]["可签字人"]
        assert signers == ["陈望"]
        rejected, message = claim_service.action(claim_id, "交签字", {"签字人": "周恺"})
        assert not rejected["ok"]
        assert rejected["合同编号"] == "CONT-0005"
        assert rejected["条款编号"] == "CLA-0501"
        passed, _ = claim_service.action(claim_id, "交签字", {"签字人": "陈望"})
        assert passed["ok"]


class TestConfirmRemovesCandidate:
    def test_confirmed_evidence_not_reoffered(self):
        index = next(row["id"] for row in store.rows("risk_result")
                     if row["评估编号"] == "RISK-0402")
        SERVICES["risk_result"].run_action(index, "评估确认")
        items, total = candidates(**{"风险等级": "高", "确认状态": "未确认"})
        assert "RISK-0402" not in {row["评估编号"] for row in items}
        items, total = candidates(**{"复核范围": "CONT-0004｜高风险｜未确认"})
        assert "RISK-0402" not in {row["评估编号"] for row in items}
