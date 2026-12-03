"""溶液标定领域服务。

标定登记可携带「领用编号」，系统从试剂批次对照单的标定领用清单固化采用依据
（原表行、瓶身号、有效期限、核验记录）。标定确认时强制核对：

- 对应领用必须已确认且仍在效，退回件不得用于标定；
- 采用的批次/瓶身不可替换，溯源字段一经登记即锁定；
- 已确定采用的标定始终保留原表行、瓶身号和有效期，审批员可回查采用依据。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.reagent_check import reagent_check_service
from app.store import store

# 溯源字段随标定记录持久化，不依赖对照单后续变化。
TRACE_FIELDS = [
    "领用编号", "对照行编号", "来源编号", "原表行号", "瓶身号",
    "批次编号", "核验编号", "采用依据", "资格快照",
]


class SolutionService(BaseModuleService):
    MODULE = "solution"
    ENTITY = "溶液标定"
    OPERATION_TERM = "标定确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "溶液名称", "标定日期", "标定浓度", "有效期限", "负责人", "附注",
        "领用编号", "对照行编号", "来源编号", "原表行号", "瓶身号",
        "批次编号", "核验编号",
    ]
    REQUIRED_FIELDS = ["溶液名称", "标定日期", "标定浓度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"标定确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        claim_code = str(values.get("领用编号") or "").strip()
        snapshot = None
        if claim_code:
            snapshot = reagent_check_service.claim_snapshot(claim_code)
            if snapshot is None:
                return None, ["领用编号"]
        entry, missing = super()._create_entry(values)
        if entry is None or snapshot is None:
            return entry, missing
        # 从领用清单同步采用依据，标定员按瓶身登记办理前次领件，不允许自行改写。
        entry["领用编号"] = snapshot["领用编号"]
        entry["对照行编号"] = snapshot["对照行编号"]
        entry["来源编号"] = snapshot["来源编号"]
        entry["原表行号"] = snapshot["原表行号"]
        entry["瓶身号"] = snapshot["瓶身号"]
        entry["批次编号"] = snapshot["批次编号"]
        entry["核验编号"] = snapshot["核验编号"]
        entry["采用依据"] = snapshot["采用依据"]
        entry["资格快照"] = snapshot["资格快照"]
        # 标定记录自身的有效期限跟随所采用交接证据登记的有效期。
        entry["有效期限"] = snapshot["有效期限"]
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action != "标定确认":
            return super()._run_action(entry_id, action)
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        claim_code = entry.get("领用编号")
        if not claim_code:
            return None, "缺少领用编号，无法核对试剂批次采用依据，不能标定确认"
        snapshot = reagent_check_service.claim_snapshot(claim_code)
        if snapshot is None:
            return None, f"领用 {claim_code} 已不存在，采用依据无法追溯"
        if snapshot["状态"] != "已确认":
            return None, f"领用 {claim_code} 尚未确认采用依据，不能标定确认"
        # 不能换到另一个批次：登记时锁定的对照行/瓶身/有效期必须与领用资料一致。
        for field in ("对照行编号", "瓶身号", "批次编号", "有效期限", "原表行号"):
            if str(entry.get(field, "")) != str(snapshot.get(field, "")):
                return None, (
                    f"溯源字段 {field} 与领用 {claim_code} 现行登记不一致，"
                    "批次不可替换，须退回补证后办理"
                )
        qualification = snapshot.get("资格快照") or {}
        if qualification.get("是否在效") is False:
            return None, (
                f"领用 {claim_code} 确认时已不具备领取资格"
                f"（有效期限 {snapshot['有效期限']}），不能标定确认"
            )
        # 回写最新资格与依据，同时保留登记时的历史快照，审批端两版都能查。
        entry["资格快照"] = snapshot["资格快照"]
        entry["采用依据"] = snapshot["采用依据"]
        return super()._run_action(entry_id, action)
