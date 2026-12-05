"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。

复核领取是跨模块办理：`/api/review_claim/candidates` 按复核范围/风险等级/领取状态列出评估依据，
`/api/review_claim/claims` 列出领取记录，`/api/review_claim/claims/{编号}/actions` 办理续领、在途延长和交签字。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for
from app.services.review_claim import claim_service

router = APIRouter(prefix="/api", tags=["业务资源"])

CLAIM_FILTERS = (
    "合同编号", "条款编号", "评估编号", "风险等级", "风险证据",
    "领取状态", "确认状态", "经办人", "复核范围",
)


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


def _filters(request: Request, allowed) -> dict[str, str]:
    return {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in allowed and value.strip()
    }


def _allowed(service) -> tuple[str, ...]:
    """列表可用的筛选字段 = 自身字段 + 查询字段（含复核范围、kind/waiting 等复合因子）。"""
    extra = [*getattr(service, "LIST_FIELDS", []), *getattr(service, "LIST_FILTERS", []),
             "kind", "waiting"]
    scope_field = getattr(service, "CLAIM_SCOPE_FIELD", "")
    if scope_field:
        extra.append(scope_field)
    return tuple(dict.fromkeys(extra))


# ---- 复核领取：候选与办理 ----
# 固定路径必须排在 /{module}/{entry_id} 之前注册，否则会被当成记录编号。


@router.get("/review_claim/candidates", response_model=PageResult[dict])
def list_candidates(
    request: Request,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    filters = _filters(request, CLAIM_FILTERS)
    items, total = claim_service.candidates(filters=filters, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/review_claim/candidates/summary", response_model=dict)
def candidates_summary(request: Request) -> dict[str, Any]:
    return claim_service.summary(_filters(request, CLAIM_FILTERS))


@router.get("/review_claim/claims", response_model=PageResult[dict])
def list_claims(
    request: Request,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    filters = _filters(
        request,
        ("领取编号", "合同编号", "条款编号", "评估编号", "经办人", "签字人", "状态", "复核范围"),
    )
    items, total = claim_service.claims(filters=filters, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/review_claim/claims/{claim_id}", response_model=dict)
def get_claim(claim_id: int) -> dict[str, Any]:
    claim = claim_service.get_claim(claim_id)
    if claim is None:
        raise HTTPException(status_code=404, detail=f"复核领取 {claim_id} 不存在或已归档")
    return claim


@router.post("/review_claim/claims", response_model=ActionResult)
def submit_claim(payload: EntryPayload) -> ActionResult:
    """按选中范围直接办理复核领取：选中项必须来自当前筛选，过期项不会被换成别的合同。"""
    entry, message = claim_service.submit(payload.values)
    return ActionResult(ok=bool(entry and entry.get("ok")), message=message, entry=entry)


@router.post("/review_claim/claims/{claim_id}/actions", response_model=ActionResult)
def run_claim_action(claim_id: int, payload: ActionPayload) -> ActionResult:
    entry, message = claim_service.action(claim_id, payload.action.strip(), payload.values)
    return ActionResult(ok=bool(entry and entry.get("ok")), message=message, entry=entry)


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = _filters(request, _allowed(service))
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(
        items=[service.decorate(item) for item in items],
        total=total, page=page, size=size,
    )


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = _filters(request, _allowed(service))
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(entry_id, payload.action.strip())
    return ActionResult(ok=entry is not None, message=message, entry=entry)
