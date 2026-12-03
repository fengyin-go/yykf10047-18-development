"""试剂批次对照单路由：原表导入、对照登记/核验查询、标定领用与退回补证。

与通用资源路由分开，因为对照单的一次操作要同时写来源、登记行、核验、领用四类记录，
业务判断全部留在 ReagentCheckService，路由层只做参数解析。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.schemas import PageResult
from app.services.reagent_check import IMPORT_FIELDS, reagent_check_service

router = APIRouter(prefix="/api/reagent-check", tags=["试剂批次对照单"])


class ImportRowsPayload(BaseModel):
    filename: str = "未命名交接表"
    rows: list[dict[str, Any]]


class ClaimPayload(BaseModel):
    entry_id: int
    receiver: str
    usage: str = ""


class ConfirmPayload(BaseModel):
    evidence_source: str = ""
    remark: str = ""
    entry_id: int | None = None


class ReturnPayload(BaseModel):
    reason: str


class SupplementPayload(BaseModel):
    note: str


class ReviewPayload(BaseModel):
    conclusion: str


def _record_or_404(record_id: int) -> dict[str, Any]:
    record = reagent_check_service.get_record(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"对照单记录 {record_id} 不存在")
    return record


@router.get("/template")
def download_template() -> dict[str, Any]:
    """返回原表必需列名，前端据此生成 CSV 模板。"""
    return {"fields": IMPORT_FIELDS}


@router.post("/import")
async def import_sheet(request: Request, filename: str = Query(default="未命名交接表")) -> dict[str, Any]:
    """接收 text/csv 原表原文，或 application/json 的 {filename, rows}。

    不走 multipart，避免引入额外依赖；前端用 FileReader 读出文本后原样 POST。
    """
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("application/json"):
        payload = ImportRowsPayload.model_validate(await request.json())
        result = reagent_check_service.import_sheet(payload.filename, payload.rows)
    else:
        raw = await request.body()
        if not raw:
            raise HTTPException(status_code=400, detail="导入内容为空")
        result = reagent_check_service.parse_sheet(filename, raw)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@router.get("/records/{record_type}", response_model=PageResult[dict])
def list_records(
    record_type: str,
    request: Request,
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=50, ge=1, le=200),
) -> PageResult[dict]:
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key not in {"status", "page", "size"} and value.strip()
    }
    items, total = reagent_check_service.list_records(
        record_type, filters=filters, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/records/detail/{record_id}")
def get_record(record_id: int) -> dict[str, Any]:
    return _record_or_404(record_id)


@router.post("/claims")
def create_claim(payload: ClaimPayload) -> dict[str, Any]:
    claim, message = reagent_check_service.create_claim(
        payload.entry_id, payload.receiver, payload.usage)
    if claim is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": claim}


@router.post("/claims/{claim_id}/confirm")
def confirm_claim(claim_id: int, payload: ConfirmPayload) -> dict[str, Any]:
    claim, message = reagent_check_service.confirm_claim(
        claim_id,
        evidence_source=payload.evidence_source,
        remark=payload.remark,
        requested_entry_id=payload.entry_id,
    )
    if claim is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": claim}


@router.post("/claims/{claim_id}/return")
def return_claim(claim_id: int, payload: ReturnPayload) -> dict[str, Any]:
    claim, message = reagent_check_service.return_claim(claim_id, payload.reason)
    if claim is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": claim}


@router.post("/claims/{claim_id}/supplement")
def supplement_claim(claim_id: int, payload: SupplementPayload) -> dict[str, Any]:
    claim, message = reagent_check_service.supplement_and_reopen(claim_id, payload.note)
    if claim is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": claim}


@router.post("/checks/{check_id}/review")
def review_check(check_id: int, payload: ReviewPayload) -> dict[str, Any]:
    check, message = reagent_check_service.review_check(check_id, payload.conclusion)
    if check is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": check}
