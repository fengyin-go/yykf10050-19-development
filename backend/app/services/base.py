"""模块服务基类：共享查询、登记、动作和统计骨架，业务差异留在各模块文件。

列表统一经由 `filter_rows` 过滤，子类可以覆盖它以支持集合筛选（如风险等级多选）。
参与复核领用的模块会覆盖 `claim_status` / `_filter_claim_scope`，让每条结果都带上
「合同」或「评估依据」的类别与「等候领用」或「已经领用」的领取状态。
"""
from __future__ import annotations

from typing import Any

from app.store import store


class BaseModuleService:
    MODULE = ""
    ENTITY = ""
    ENTITY_KIND = ""
    LIST_FIELDS: list[str] = []
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER: list[str] = []
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None
    CLAIM_STATUS_FIELD = "领取状态"
    CLAIM_WAITING = "等候领用"
    CLAIM_TAKEN = "已经领用"
    CLAIM_SCOPE_FIELD = ""

    def kind(self) -> str:
        return self.ENTITY_KIND or self.ENTITY

    def filter_rows(
        self, rows: list[dict[str, Any]], filters: dict[str, str]
    ) -> list[dict[str, Any]]:
        for field, expected in filters.items():
            if field == "kind":
                if expected == self.kind():
                    continue
                rows = []
            elif field == "waiting":
                rows = [
                    row for row in rows
                    if self.claim_status(row) == (self.CLAIM_WAITING if expected in ("1", "true") else self.CLAIM_TAKEN)
                ]
            elif self.CLAIM_SCOPE_FIELD and field == self.CLAIM_SCOPE_FIELD:
                rows = self._filter_claim_scope(rows, expected)
            elif field == "风险等级":
                wanted = {value.strip() for value in expected.split(",") if value.strip()}
                rows = [
                    row for row in rows
                    if not wanted or str(row.get(field, "")) in wanted
                ]
            elif field == self.CLAIM_STATUS_FIELD:
                rows = [
                    row for row in rows
                    if self.claim_status(row) == expected
                ]
            elif field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        return rows

    def _filter_claim_scope(self, rows, expected):
        """复核范围筛选：等待领用的按范围本身命中，已经领用的再比对原合同。"""
        return rows

    def claim_status(self, row: dict[str, Any]) -> str:
        """默认没有领取记录：按持久化字段给出领取状态。"""
        return row.get(self.CLAIM_STATUS_FIELD) or self.CLAIM_WAITING

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        rows = self.filter_rows(rows, filters or {})
        if keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            rows = [row for row in rows if keyword.casefold() in str(row.get(field, "")).casefold()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def decorate(self, row: dict[str, Any]) -> dict[str, Any]:
        """列表/详情统一补上业务对象类别和领取状态，不改动持久化记录。"""
        view = dict(row)
        view["kind"] = self.kind()
        if self.CLAIM_STATUS_FIELD in row or self.claim_status(row):
            view[self.CLAIM_STATUS_FIELD] = self.claim_status(row)
        return view

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        return self.decorate(entry) if entry else None

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        self.after_create(entry)
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        hold = self.ACTION_HOLD
        if hold and action == hold['action']:
            field = hold['match_field']
            if not entry.get(field):
                return None, f"缺少{field}，无法核验"
            if any(row.get(field) == entry[field] and row['status'] == hold['source_status']
                   for row in store.rows(hold['source'])):
                return None, hold['message']
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        self.after_action(entry, action)
        return entry, f"{self.ENTITY}已{action}"

    def domain_snapshot(self) -> dict[str, Any]:
        """返回本模块的状态统计与业务对象，供其他模块读取。"""
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }


    def after_create(self, entry):
        pass

    def after_action(self, entry, action):
        pass

