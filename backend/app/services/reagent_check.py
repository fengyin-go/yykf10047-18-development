"""试剂批次对照单领域服务。

承接试剂配制台账合并导入之前缺失的对照环节：

- 交接原表（台账）导入后生成「对照来源」与「对照登记行」，同号且登记一致的行只记一次；
- 同一批次出现多种有效期时，两行登记各自保留并标记冲突，另开「核验记录」并列两笔交接证据，
  系统不静默把任何一行解释为统一的可领批次；
- 「标定领用」即同步给溶液标定人员的领用清单：按瓶身登记领取，冲突出现时须写明采用的交接证据
  才能确认，确认时留存领件实际资格与采用依据快照，且不能换到另一个批次；
- 退回补证按原领件资料留痕，前次确认日期与用量仍可回查。

数据与其他模块一样以 JSON 行存在 store 的 reagent_check 模块下，用 record_type 区分四类记录。
"""
from __future__ import annotations

import csv
import hashlib
import io
from datetime import date
from typing import Any

from app.store import store

MODULE = "reagent_check"

# 交接原表需要登记的列；原表行号用于回溯原表具体行。
IMPORT_FIELDS = ["试剂名称", "批次编号", "瓶身号", "有效期限", "交接班次", "原表行号"]

SOURCE_STATUS = ["已登记"]

# 允许导入的记录类型，防止前端串号。
RECORD_TYPES = {"source", "entry", "check", "claim"}


def _today() -> str:
    return date.today().isoformat()


def _new_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _human_code(prefix: str, number: int) -> str:
    return f"{prefix}-{number:04d}"


def _sheet_fingerprint(rows_in: list[dict[str, Any]]) -> str:
    """整表内容指纹：同一原表上传两次只生成一个对照来源。"""
    joined = "\n".join(
        "|".join(str(row.get(field, "")) for field in IMPORT_FIELDS)
        for row in rows_in
    )
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _entry_key(values: dict[str, Any]) -> tuple[str, str, str, str]:
    """同号且登记一致的判定键：试剂、批次、瓶身号、有效期全部一致才算同一笔登记。"""
    return (
        str(values.get("试剂名称", "")).strip(),
        str(values.get("批次编号", "")).strip(),
        str(values.get("瓶身号", "")).strip(),
        str(values.get("有效期限", "")).strip(),
    )


class ReagentCheckService:
    """对照单全部写操作都在 store.edit 事务内完成，校验读取同一份快照。"""

    MODULE = MODULE
    ENTITY = "试剂批次对照单"

    # ------------------------------------------------------------------ 查询
    def _records(self, record_type: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(MODULE)
            if row.get("record_type") == record_type
        ]

    def list_records(
        self,
        record_type: str,
        *,
        filters: dict[str, str] | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        if record_type not in RECORD_TYPES:
            return [], 0
        rows = self._records(record_type)
        for field, expected in (filters or {}).items():
            expected = expected.strip()
            if expected:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if status:
            rows = [row for row in rows if row.get("状态") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_record(self, record_id: int) -> dict[str, Any] | None:
        return store.find(MODULE, record_id)

    def _find_claim(self, rows: list[dict[str, Any]], claim_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in rows
             if row.get("record_type") == "claim" and row.get("id") == claim_id),
            None,
        )

    def _find_entry(self, rows: list[dict[str, Any]], entry_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in rows
             if row.get("record_type") == "entry" and row.get("id") == entry_id),
            None,
        )

    # ------------------------------------------------------------- 资格判定
    @staticmethod
    def _entry_eligible(entry: dict[str, Any], as_of: str | None = None) -> bool:
        """领件实际资格：登记未退回、未暂停且有效期限不早于判定日期。"""
        as_of = as_of or _today()
        if entry.get("状态") not in ("可领取", "已领用"):
            return False
        return str(entry.get("有效期限", "")) >= as_of

    def _open_conflict(self, rows: list[dict[str, Any]], entry: dict[str, Any]) -> dict[str, Any] | None:
        # 核验记录被审批员标记「已核验」只代表已登记核对结论，两种有效期仍并列存在，
        # 冲突不因此消失：新领用与确认仍须强制采用依据，不能静默放行。
        return next(
            (row for row in rows
             if row.get("record_type") == "check"
             and row.get("批次编号") == entry.get("批次编号")
             and row.get("试剂名称") == entry.get("试剂名称")),
            None,
        )

    def _recompute_conflicts(self, rows: list[dict[str, Any]]) -> None:
        """按批次重算有效期冲突：有两种及以上有效期即冲突，逐笔登记并列保留。"""
        entries = [row for row in rows if row.get("record_type") == "entry"]
        grouped: dict[tuple[str, str], set[str]] = {}
        for entry in entries:
            key = (entry["试剂名称"], entry["批次编号"])
            grouped.setdefault(key, set()).add(str(entry["有效期限"]))

        checks = [row for row in rows if row.get("record_type") == "check"]
        for (reagent, batch), expiry_set in grouped.items():
            conflict = len(expiry_set) > 1
            batch_entries = [
                entry for entry in entries
                if entry["试剂名称"] == reagent and entry["批次编号"] == batch
            ]
            for entry in batch_entries:
                entry["有效期冲突"] = conflict
            if not conflict:
                continue
            existing = next(
                (row for row in checks
                 if row.get("试剂名称") == reagent and row.get("批次编号") == batch),
                None,
            )
            evidence = [
                {
                    "对照行编号": entry["对照行编号"],
                    "瓶身号": entry["瓶身号"],
                    "有效期限": entry["有效期限"],
                    "交接班次": entry["交接班次"],
                    "原表行号": entry["原表行号"],
                    "来源编号": entry["来源编号"],
                    "原表文件名": entry["原表文件名"],
                }
                for entry in sorted(batch_entries, key=lambda item: item["id"])
            ]
            if existing is None:
                # 晚班文件带来新有效期时开一条核验记录，两笔登记并列，不指定哪笔可领。
                check = {
                    "id": _new_id(rows),
                    "record_type": "check",
                    "核验编号": _human_code("CHK", len(checks) + 1),
                    "试剂名称": reagent,
                    "批次编号": batch,
                    "状态": "待核验",
                    "冲突说明": f"批次 {batch} 在交接文件中存在 {len(expiry_set)} 种有效期限，须核对实际采用的交接证据",
                    "登记对照": evidence,
                    "处理记录": [],
                }
                rows.append(check)
                checks.append(check)
            else:
                existing["登记对照"] = evidence
                existing["冲突说明"] = (
                    f"批次 {batch} 在交接文件中存在 {len(expiry_set)} 种有效期限，须核对实际采用的交接证据"
                )
            # 冲突可能在领用之后才由新交接文件报告：把核验记录回填给该批次未结案的领用，
            # 标定员打开领用清单即可看到冲突核验入口，确认环节同样强制采用依据。
            for other in rows:
                if (
                    other.get("record_type") == "claim"
                    and other.get("批次编号") == batch
                    and other.get("试剂名称") == reagent
                    and other.get("状态") != "已退回"
                    and not other.get("核验编号")
                ):
                    other["核验编号"] = next(
                        row["核验编号"] for row in checks
                        if row.get("试剂名称") == reagent and row.get("批次编号") == batch
                    )

    # ---------------------------------------------------------------- 导入
    def import_sheet(self, filename: str, rows_in: list[dict[str, Any]]) -> dict[str, Any]:
        """导入一份交接原表，返回来源、新增/跳过登记行与冲突核验情况。"""
        filename = (filename or "未命名交接表").strip()
        cleaned: list[dict[str, Any]] = []
        for raw in rows_in:
            values = {
                field: str(raw.get(field, "") or "").strip()
                for field in IMPORT_FIELDS
            }
            if not values["试剂名称"] and not values["批次编号"]:
                continue
            cleaned.append(values)
        if not cleaned:
            return {"ok": False, "message": "原表没有可导入的试剂批次行"}

        fingerprint = _sheet_fingerprint(cleaned)
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            duplicate_source = next(
                (row for row in rows
                 if row.get("record_type") == "source" and row.get("内容指纹") == fingerprint),
                None,
            )
            if duplicate_source is not None:
                # 同一原表上传两次：B16 只生成一个该表登记的来源，登记行也不重复记。
                return {
                    "ok": True,
                    "message": f"原表与来源 {duplicate_source['来源编号']} 内容一致，已跳过重复导入",
                    "source": duplicate_source,
                    "added_entries": [],
                    "skipped_entries": [
                        self._find_entry(rows, eid) for eid in duplicate_source.get("登记行 ids", [])
                    ],
                    "conflict_checks": self._conflict_summary(rows),
                }

            sources = [row for row in rows if row.get("record_type") == "source"]
            source = {
                "id": _new_id(rows),
                "record_type": "source",
                "来源编号": _human_code("SRC", len(sources) + 1),
                "原表文件名": filename,
                "导入时间": _today(),
                "内容指纹": fingerprint,
                "状态": SOURCE_STATUS[0],
                "登记行 ids": [],
            }
            rows.append(source)

            existing_entries = [row for row in rows if row.get("record_type") == "entry"]
            added: list[dict[str, Any]] = []
            skipped: list[dict[str, Any]] = []
            entry_seq = len(existing_entries)
            for values in cleaned:
                same = next(
                    (entry for entry in existing_entries if _entry_key(entry) == _entry_key(values)),
                    None,
                )
                if same is not None:
                    # 同号且登记一致的行重复导入只记一次，仅补记来自哪份原表。
                    same.setdefault("出现来源", [])
                    if source["来源编号"] not in same["出现来源"]:
                        same["出现来源"].append(source["来源编号"])
                    source["登记行 ids"].append(same["id"])
                    skipped.append(same)
                    continue
                entry_seq += 1
                entry = {
                    "id": _new_id(rows),
                    "record_type": "entry",
                    "对照行编号": _human_code("DZ", entry_seq),
                    "试剂名称": values["试剂名称"],
                    "批次编号": values["批次编号"],
                    "瓶身号": values["瓶身号"],
                    "有效期限": values["有效期限"],
                    "交接班次": values["交接班次"],
                    "原表行号": values["原表行号"],
                    "来源编号": source["来源编号"],
                    "原表文件名": filename,
                    "出现来源": [source["来源编号"]],
                    "状态": "可领取",
                    "有效期冲突": False,
                }
                rows.append(entry)
                existing_entries.append(entry)
                source["登记行 ids"].append(entry["id"])
                added.append(entry)

            self._recompute_conflicts(rows)
            return {
                "ok": True,
                "message": (
                    f"原表已导入为 {source['来源编号']}：新增登记 {len(added)} 行，"
                    f"重复跳过 {len(skipped)} 行"
                ),
                "source": source,
                "added_entries": added,
                "skipped_entries": skipped,
                "conflict_checks": self._conflict_summary(rows),
            }

    def parse_sheet(self, filename: str, content: bytes) -> dict[str, Any]:
        """解析上传的 CSV 原表（UTF-8，带不带 BOM 均可），再走统一导入逻辑。"""
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            return {"ok": False, "message": "原表须为 UTF-8 编码的 CSV 文件"}
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None or not set(IMPORT_FIELDS).issubset(set(reader.fieldnames)):
            return {"ok": False, "message": f"原表缺少必需列：{'、'.join(IMPORT_FIELDS)}"}
        return self.import_sheet(filename, list(reader))

    def _conflict_summary(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "核验编号": row["核验编号"],
                "试剂名称": row["试剂名称"],
                "批次编号": row["批次编号"],
                "状态": row["状态"],
                "登记对照": row["登记对照"],
            }
            for row in rows
            if row.get("record_type") == "check"
        ]

    # ---------------------------------------------------------------- 领取
    def create_claim(self, entry_id: int, receiver: str, usage: str = "") -> tuple[dict[str, Any] | None, str]:
        """标定员按瓶身登记从对照单领取一笔批次，生成同步到领用清单的记录。"""
        receiver = receiver.strip()
        if not receiver:
            return None, "领取人不能为空"
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            entry = self._find_entry(rows, entry_id)
            if entry is None:
                return None, f"对照登记行 {entry_id} 不存在"
            active = next(
                (row for row in rows
                 if row.get("record_type") == "claim"
                 and row.get("对照行编号") == entry["对照行编号"]
                 and row.get("状态") != "已退回"),
                None,
            )
            if active is not None:
                return None, f"该瓶身已存在未结案领用 {active['领用编号']}，不能重复领取"
            if entry["状态"] == "暂停使用":
                return None, "该登记行已暂停使用，不能领取"
            if entry["状态"] == "已退回":
                return None, "该登记行已退回，须补证后重新登记才能领取"
            claims = [row for row in rows if row.get("record_type") == "claim"]
            claim = {
                "id": _new_id(rows),
                "record_type": "claim",
                "领用编号": _human_code("LY", len(claims) + 1),
                "对照行编号": entry["对照行编号"],
                "对照行 id": entry["id"],
                "来源编号": entry["来源编号"],
                "试剂名称": entry["试剂名称"],
                "批次编号": entry["批次编号"],
                "瓶身号": entry["瓶身号"],
                "有效期限": entry["有效期限"],
                "交接班次": entry["交接班次"],
                "原表行号": entry["原表行号"],
                "核验编号": None,
                "领取人": receiver,
                "领取日期": _today(),
                "用量": usage,
                "状态": "待确认",
                "确认日期": None,
                "采用依据": None,
                "资格快照": None,
                "退回补证": [],
            }
            conflict = self._open_conflict(rows, entry)
            if conflict is not None:
                claim["核验编号"] = conflict["核验编号"]
            rows.append(claim)
            if entry["状态"] == "可领取":
                entry["状态"] = "已领用"
            return claim, f"已按瓶身号 {entry['瓶身号']} 生成领用 {claim['领用编号']}，待确认采用依据"

    # ---------------------------------------------------------------- 确认
    def confirm_claim(
        self,
        claim_id: int,
        *,
        evidence_source: str = "",
        remark: str = "",
        requested_entry_id: int | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """冲突出现时确认领用：须指明采用的交接证据，并留存领件实际资格快照。"""
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            claim = self._find_claim(rows, claim_id)
            if claim is None:
                return None, f"领用记录 {claim_id} 不存在"
            if claim["状态"] == "已确认":
                return None, f"领用 {claim['领用编号']} 已确认，采用依据不得改写"
            if claim["状态"] == "已退回":
                return None, "该领用已退回，须按原领件资料补证后重新办理"
            entry = self._find_entry(rows, claim["对照行 id"])
            if entry is None:
                return None, "对照登记行缺失，无法核对领件资格"
            # 不能借确认环节换到另一个批次/另一瓶。
            if requested_entry_id is not None and int(requested_entry_id) != entry["id"]:
                return None, "确认时不能改用其他批次，须另行发起领用"
            if claim["批次编号"] != entry["批次编号"] or claim["瓶身号"] != entry["瓶身号"]:
                return None, "领用资料与对照登记不一致，不能确认"

            conflict = self._open_conflict(rows, entry)
            evidence_source = evidence_source.strip()
            if conflict is not None and not evidence_source:
                return None, (
                    f"批次 {entry['批次编号']} 存在有效期冲突（{conflict['核验编号']}），"
                    "须写明实际采用的交接证据（来源编号或原表行号）后才能确认"
                )
            if conflict is not None:
                matched = next(
                    (item for item in conflict["登记对照"]
                     if evidence_source in (item["来源编号"], str(item["原表行号"]))
                     or evidence_source == item["对照行编号"]),
                    None,
                )
                if matched is None:
                    return None, "采用依据未在该批次的交接证据中找到，请核对来源编号或原表行号"
                if matched["对照行编号"] != entry["对照行编号"]:
                    return None, (
                        "采用依据指向另一笔交接登记，不能确认本领用；"
                        "如实际改用该批请另开领用"
                    )
                claim["核验编号"] = conflict["核验编号"]
                claim["采用依据"] = {
                    "核验编号": conflict["核验编号"],
                    "来源编号": matched["来源编号"],
                    "原表文件名": matched["原表文件名"],
                    "原表行号": matched["原表行号"],
                    "交接班次": matched["交接班次"],
                    "对照行编号": matched["对照行编号"],
                    "瓶身号": matched["瓶身号"],
                    "有效期限": matched["有效期限"],
                    "备注": remark.strip(),
                }
                conflict["处理记录"].append({
                    "时间": _today(),
                    "领用编号": claim["领用编号"],
                    "采用来源编号": matched["来源编号"],
                    "采用原表行号": matched["原表行号"],
                    "有效期限": matched["有效期限"],
                    "备注": remark.strip(),
                })
            else:
                claim["采用依据"] = {
                    "来源编号": entry["来源编号"],
                    "原表文件名": entry["原表文件名"],
                    "原表行号": entry["原表行号"],
                    "交接班次": entry["交接班次"],
                    "对照行编号": entry["对照行编号"],
                    "瓶身号": entry["瓶身号"],
                    "有效期限": entry["有效期限"],
                    "备注": remark.strip(),
                }

            eligible = self._entry_eligible(entry)
            # 留存确认当时的领件实际资格，审批员事后可查。
            claim["资格快照"] = {
                "判定日期": _today(),
                "是否在效": eligible,
                "登记状态": entry["状态"],
                "有效期限": entry["有效期限"],
                "有效期冲突": bool(entry.get("有效期冲突")),
            }
            if not eligible:
                return None, (
                    f"瓶身号 {entry['瓶身号']} 当前不具备领取资格"
                    f"（状态 {entry['状态']}，有效期限 {entry['有效期限']}），不能确认"
                )
            claim["状态"] = "已确认"
            claim["确认日期"] = _today()
            return claim, f"领用 {claim['领用编号']} 已确认，采用依据与资格快照已留存"

    # ------------------------------------------------------------ 退回补证
    def return_claim(self, claim_id: int, reason: str) -> tuple[dict[str, Any] | None, str]:
        """退回时按原领件资料补证留痕；前次确认的日期与用量保留可回查。"""
        reason = reason.strip()
        if not reason:
            return None, "退回补证原因不能为空"
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            claim = self._find_claim(rows, claim_id)
            if claim is None:
                return None, f"领用记录 {claim_id} 不存在"
            if claim["状态"] == "已退回":
                return None, f"领用 {claim['领用编号']} 已退回"
            entry = self._find_entry(rows, claim["对照行 id"])
            history = {
                "退回时间": _today(),
                "退回原因": reason,
                "原状态": claim["状态"],
                "原确认日期": claim.get("确认日期"),
                "原用量": claim.get("用量"),
                "原采用依据": claim.get("采用依据"),
                "原资格快照": claim.get("资格快照"),
            }
            claim["退回补证"].append(history)
            claim["状态"] = "已退回"
            if entry is not None and entry["状态"] == "已领用":
                entry["状态"] = "已退回"
            return claim, f"领用 {claim['领用编号']} 已退回并留存原领件资料，补证后可重新办理"

    # ------------------------------------------------------------ 补证重办
    def supplement_and_reopen(
        self, claim_id: int, supplement_note: str
    ) -> tuple[dict[str, Any] | None, str]:
        """退回补证后按原领件资料重新办理：领用编号与瓶身批次不变，须再次确认采用依据。"""
        supplement_note = supplement_note.strip()
        if not supplement_note:
            return None, "补证说明不能为空"
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            claim = self._find_claim(rows, claim_id)
            if claim is None:
                return None, f"领用记录 {claim_id} 不存在"
            if claim["状态"] != "已退回":
                return None, f"领用 {claim['领用编号']} 未退回，无须补证重办"
            entry = self._find_entry(rows, claim["对照行 id"])
            if entry is None:
                return None, "对照登记行缺失，不能重新办理"
            claim["退回补证"].append({
                "补证时间": _today(),
                "补证说明": supplement_note,
            })
            # 原领件资料（瓶身号、批次、有效期、来源）保持不变，重新进入待确认；
            # 前次确认与退回历史仍留在退回补证中可回查。
            claim["状态"] = "待确认"
            claim["确认日期"] = None
            claim["采用依据"] = None
            claim["资格快照"] = None
            if entry["状态"] == "已退回":
                entry["状态"] = "已领用"
            if not claim.get("核验编号"):
                conflict = self._open_conflict(rows, entry)
                if conflict is not None:
                    claim["核验编号"] = conflict["核验编号"]
            return claim, (
                f"领用 {claim['领用编号']} 已按原领件资料补证重办，"
                "请重新核对采用依据后提交确认"
            )

    # ------------------------------------------------------------ 核验处理
    def review_check(self, check_id: int, conclusion: str) -> tuple[dict[str, Any] | None, str]:
        """审批员对核验记录给出核对结论；仅记录核对，不替标定员选择批次。"""
        conclusion = conclusion.strip()
        if not conclusion:
            return None, "核验结论不能为空"
        with store.edit(MODULE):
            rows = store.rows(MODULE)
            check = next(
                (row for row in rows
                 if row.get("record_type") == "check" and row.get("id") == check_id),
                None,
            )
            if check is None:
                return None, f"核验记录 {check_id} 不存在"
            check["状态"] = "已核验"
            check["处理记录"].append({
                "时间": _today(),
                "核验结论": conclusion,
                "登记对照": check["登记对照"],
            })
            return check, f"核验 {check['核验编号']} 已登记核对结论，两笔登记仍并列保留"

    # ----------------------------------------------------- 供溶液标定读取
    def claim_snapshot(self, claim_code: str) -> dict[str, Any] | None:
        """按领用编号返回采用依据快照，溶液标定登记时据此固化溯源字段。"""
        claim = next(
            (row for row in store.rows(MODULE)
             if row.get("record_type") == "claim" and row.get("领用编号") == claim_code),
            None,
        )
        if claim is None:
            return None
        return {
            "领用编号": claim["领用编号"],
            "对照行编号": claim["对照行编号"],
            "来源编号": claim["来源编号"],
            "原表行号": claim["原表行号"],
            "瓶身号": claim["瓶身号"],
            "批次编号": claim["批次编号"],
            "有效期限": claim["有效期限"],
            "核验编号": claim.get("核验编号"),
            "状态": claim["状态"],
            "资格快照": claim.get("资格快照"),
            "采用依据": claim.get("采用依据"),
        }


reagent_check_service = ReagentCheckService()
