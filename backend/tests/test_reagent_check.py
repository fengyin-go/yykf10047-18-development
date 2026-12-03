# 试剂批次对照单：导入去重、有效期冲突、标定领用与采用依据追溯
from __future__ import annotations

import pytest

from app.services.reagent_check import reagent_check_service as svc
from app.services.solution import SolutionService
from app.store import store

MORNING = [
    {"试剂名称": "盐酸标准液", "批次编号": "B16", "瓶身号": "B16-A",
     "有效期限": "2027-06-30", "交接班次": "上午", "原表行号": "2"},
    {"试剂名称": "盐酸标准液", "批次编号": "B16", "瓶身号": "B16-B",
     "有效期限": "2027-06-30", "交接班次": "上午", "原表行号": "3"},
]
EVENING = [
    {"试剂名称": "盐酸标准液", "批次编号": "B16", "瓶身号": "B16-A",
     "有效期限": "2026-12-15", "交接班次": "晚班", "原表行号": "2"},
    {"试剂名称": "盐酸标准液", "批次编号": "B17", "瓶身号": "B17-A",
     "有效期限": "2027-09-01", "交接班次": "晚班", "原表行号": "5"},
]


@pytest.fixture(autouse=True)
def clean_check_sheet():
    with store.edit("reagent_check"):
        store.rows("reagent_check").clear()
    yield
    with store.edit("reagent_check"):
        store.rows("reagent_check").clear()


def _entries():
    return svc.list_records("entry")[0]


def _checks():
    return svc.list_records("check")[0]


def _claims():
    return svc.list_records("claim")[0]


class TestImportDedup:
    def test_same_sheet_uploaded_twice_creates_one_source(self):
        first = svc.import_sheet("上午交接.csv", MORNING)
        second = svc.import_sheet("上午交接-副本.csv", MORNING)
        sources = svc.list_records("source")[0]
        assert len(sources) == 1
        assert first["source"]["来源编号"] == second["source"]["来源编号"]
        # B16 只生成该表登记的来源，登记行同样不重复。
        assert len(_entries()) == 2
        assert second["added_entries"] == []

    def test_identical_registration_row_imported_once(self):
        svc.import_sheet("上午交接.csv", MORNING)
        again = svc.import_sheet("另一班交接.csv", MORNING)
        assert again["added_entries"] == []
        assert len(again["skipped_entries"]) == 2
        assert len(_entries()) == 2

    def test_evening_sheet_keeps_two_expiries_as_separate_entries(self):
        svc.import_sheet("上午交接.csv", MORNING)
        result = svc.import_sheet("晚班交接.csv", EVENING)
        # 晚班 B16-A 有效期不同 -> 新增一笔登记；B17 为新批次新增。
        assert {e["批次编号"] + e["瓶身号"] for e in result["added_entries"]} == {"B16B16-A", "B17B17-A"}
        b16_rows = [e for e in _entries() if e["批次编号"] == "B16"]
        expiries = {e["有效期限"] for e in b16_rows}
        assert expiries == {"2027-06-30", "2026-12-15"}
        # 两种有效期都不被静默合并，逐笔标记冲突。
        assert all(e["有效期冲突"] for e in b16_rows)


class TestConflictCheck:
    def test_conflict_opens_one_check_with_both_evidences(self):
        svc.import_sheet("上午交接.csv", MORNING)
        svc.import_sheet("晚班交接.csv", EVENING)
        checks = _checks()
        assert len(checks) == 1
        check = checks[0]
        assert check["状态"] == "待核验"
        assert {e["有效期限"] for e in check["登记对照"]} == {"2027-06-30", "2026-12-15"}
        assert {e["交接班次"] for e in check["登记对照"]} == {"上午", "晚班"}
        # 无冲突批次不产生核验记录。
        assert all(c["批次编号"] != "B17" for c in checks)

    def test_review_check_keeps_both_entries(self):
        svc.import_sheet("上午交接.csv", MORNING)
        svc.import_sheet("晚班交接.csv", EVENING)
        check = _checks()[0]
        reviewed, msg = svc.review_check(check["id"], "两笔交接证据并列，按实际领用瓶身核对")
        assert reviewed is not None and reviewed["状态"] == "已核验"
        assert len(reviewed["登记对照"]) >= 3


class TestClaimWorkflow:
    def test_claim_new_batch_then_confirm_records_qualification(self):
        svc.import_sheet("晚班交接.csv", EVENING)
        b17 = next(e for e in _entries() if e["批次编号"] == "B17")
        claim, _ = svc.create_claim(b17["id"], "标定员甲", usage="100mL")
        assert claim["状态"] == "待确认"
        confirmed, msg = svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        assert confirmed is not None
        assert confirmed["资格快照"]["是否在效"] is True
        assert confirmed["采用依据"]["瓶身号"] == "B17-A"

    def test_conflicted_claim_requires_evidence_and_cannot_switch(self):
        svc.import_sheet("上午交接.csv", MORNING)
        svc.import_sheet("晚班交接.csv", EVENING)
        morning_entry = next(
            e for e in _entries()
            if e["批次编号"] == "B16" and e["交接班次"] == "上午" and e["瓶身号"] == "B16-A"
        )
        claim, _ = svc.create_claim(morning_entry["id"], "标定员甲")
        assert claim["核验编号"] == "CHK-0001"
        # 冲突出现时不写明采用哪笔交接证据，不能确认。
        blocked, msg = svc.confirm_claim(claim["id"])
        assert blocked is None and "有效期冲突" in msg
        # 晚班来源不能用来确认上午领用（不能换到另一笔登记）。
        blocked, msg = svc.confirm_claim(claim["id"], evidence_source="SRC-0002")
        assert blocked is None and "另一笔交接登记" in msg
        # 写明实际采用的上午交接证据后确认通过。
        confirmed, msg = svc.confirm_claim(claim["id"], evidence_source="SRC-0001", remark="采用上午瓶")
        assert confirmed is not None and confirmed["状态"] == "已确认"
        assert confirmed["资格快照"]["有效期冲突"] is True
        assert confirmed["采用依据"]["有效期限"] == "2027-06-30"
        # 已确认后不能改采用依据，也不能换批次。
        again, _ = svc.confirm_claim(claim["id"], evidence_source="SRC-0002")
        assert again is None
        b17 = next(e for e in _entries() if e["批次编号"] == "B17")
        switched, _ = svc.confirm_claim(claim["id"], evidence_source="SRC-0001",
                                        requested_entry_id=b17["id"])
        assert switched is None

    def test_expired_entry_not_eligible_for_confirm(self):
        sheet = [{
            "试剂名称": "盐酸标准液", "批次编号": "B18", "瓶身号": "B18-A",
            "有效期限": "2020-01-01", "交接班次": "上午", "原表行号": "9",
        }]
        svc.import_sheet("过期交接.csv", sheet)
        entry = _entries()[0]
        claim, _ = svc.create_claim(entry["id"], "标定员甲")
        blocked, msg = svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        assert blocked is None and "不具备领取资格" in msg
        assert svc.get_record(claim["id"])["状态"] == "待确认"

    def test_return_keeps_original_claim_material_and_history(self):
        svc.import_sheet("晚班交接.csv", EVENING)
        b17 = next(e for e in _entries() if e["批次编号"] == "B17")
        claim, _ = svc.create_claim(b17["id"], "标定员甲", usage="80mL")
        svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        returned, msg = svc.return_claim(claim["id"], "瓶身标签模糊，补证后办理")
        assert returned is not None and returned["状态"] == "已退回"
        history = returned["退回补证"][0]
        # 前次已经确认的日期和用量可回查。
        assert history["原确认日期"] is not None
        assert history["原用量"] == "80mL"
        assert history["原采用依据"]["瓶身号"] == "B17-A"
        # 退回后对应登记行同步状态，且不能再确认原领用。
        again, _ = svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        assert again is None

    def test_supplement_reopens_with_original_material(self):
        svc.import_sheet("上午交接.csv", MORNING)
        svc.import_sheet("晚班交接.csv", EVENING)
        morning_entry = next(
            e for e in _entries()
            if e["批次编号"] == "B16" and e["交接班次"] == "上午" and e["瓶身号"] == "B16-A"
        )
        claim, _ = svc.create_claim(morning_entry["id"], "标定员甲", usage="80mL")
        svc.confirm_claim(claim["id"], evidence_source="SRC-0001", remark="采用上午瓶")
        svc.return_claim(claim["id"], "标签模糊补证")
        # 未退回的领用不能走补证重办。
        other_entry = next(e for e in _entries() if e["批次编号"] == "B17")
        other, _ = svc.create_claim(other_entry["id"], "标定员乙")
        blocked, _ = svc.supplement_and_reopen(other["id"], "补证")
        assert blocked is None
        # 按原领件资料补证后重新办理：编号、瓶身、批次、有效期不变。
        reopened, msg = svc.supplement_and_reopen(claim["id"], "新标签照片已归档")
        assert reopened is not None and reopened["状态"] == "待确认"
        assert reopened["瓶身号"] == "B16-A"
        assert reopened["批次编号"] == "B16"
        assert reopened["核验编号"] == "CHK-0001"
        assert reopened["采用依据"] is None and reopened["资格快照"] is None
        # 前次确认日期/用量与退回原因仍可回查。
        logs = reopened["退回补证"]
        assert logs[0]["原确认日期"] is not None and logs[0]["原用量"] == "80mL"
        assert logs[1]["补证说明"] == "新标签照片已归档"
        # 重办后仍须重新核对采用依据，冲突证据不能省。
        blocked, _ = svc.confirm_claim(claim["id"])
        assert blocked is None
        confirmed, _ = svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        assert confirmed is not None and confirmed["状态"] == "已确认"
        entry = svc.get_record(morning_entry["id"])
        assert entry["状态"] == "已领用"

    def test_conflict_still_enforced_after_check_reviewed(self):
        svc.import_sheet("上午交接.csv", MORNING)
        svc.import_sheet("晚班交接.csv", EVENING)
        check = _checks()[0]
        svc.review_check(check["id"], "审批员已核对，两笔证据并列")
        # 核验记录标记已核验不等于冲突消失：之后的领用仍须写明采用依据。
        morning_entry = next(
            e for e in _entries()
            if e["批次编号"] == "B16" and e["交接班次"] == "上午" and e["瓶身号"] == "B16-A"
        )
        claim, _ = svc.create_claim(morning_entry["id"], "标定员乙")
        assert claim["核验编号"] == "CHK-0001"
        blocked, _ = svc.confirm_claim(claim["id"])
        assert blocked is None
        confirmed, _ = svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        assert confirmed is not None and confirmed["状态"] == "已确认"

    def test_claim_before_conflict_then_evidence_still_required(self):
        # 上午那份已被标定员领走并录下瓶身号、尚未确认；晚班文件才报告有效期冲突。
        first = svc.import_sheet("上午交接.csv", MORNING)
        morning_entry = next(
            e for e in first["added_entries"] if e["瓶身号"] == "B16-A"
        )
        claim, _ = svc.create_claim(morning_entry["id"], "标定员甲", usage="100mL")
        assert claim["核验编号"] is None
        # 晚班文件带来新批次并报告 B16 有效期冲突。
        svc.import_sheet("晚班交接.csv", EVENING)
        stored_claim = svc.get_record(claim["id"])
        assert stored_claim["核验编号"] == "CHK-0001"
        # 冲突是在领用之后出现的，确认时仍不能静默放行，须核对实际交接证据。
        blocked, msg = svc.confirm_claim(claim["id"])
        assert blocked is None and "有效期冲突" in msg
        confirmed, _ = svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        assert confirmed is not None and confirmed["状态"] == "已确认"
        assert confirmed["采用依据"]["交接班次"] == "上午"

    def test_duplicate_active_claim_rejected(self):
        svc.import_sheet("晚班交接.csv", EVENING)
        b17 = next(e for e in _entries() if e["批次编号"] == "B17")
        svc.create_claim(b17["id"], "标定员甲")
        again, msg = svc.create_claim(b17["id"], "标定员乙")
        assert again is None and "不能重复领取" in msg


class TestSolutionTraceability:
    def _confirmed_claim(self):
        svc.import_sheet("上午交接.csv", MORNING)
        svc.import_sheet("晚班交接.csv", EVENING)
        morning_entry = next(
            e for e in _entries()
            if e["批次编号"] == "B16" and e["交接班次"] == "上午" and e["瓶身号"] == "B16-A"
        )
        claim, _ = svc.create_claim(morning_entry["id"], "标定员甲")
        svc.confirm_claim(claim["id"], evidence_source="SRC-0001")
        return svc.get_record(claim["id"])

    def test_solution_snapshots_source_row_bottle_and_expiry(self):
        claim = self._confirmed_claim()
        solution = SolutionService()
        entry, missing = solution.create_entry({
            "溶液名称": "盐酸滴定液", "标定日期": "2026-12-03",
            "标定浓度": "0.1002", "负责人": "标定员甲",
            "领用编号": claim["领用编号"],
        })
        assert missing == []
        assert entry["原表行号"] == "2"
        assert entry["瓶身号"] == "B16-A"
        assert entry["有效期限"] == "2027-06-30"
        assert entry["核验编号"] == "CHK-0001"
        assert entry["采用依据"]["来源编号"] == "SRC-0001"

    def test_solution_confirm_blocked_without_claim(self):
        solution = SolutionService()
        entry, _ = solution.create_entry({
            "溶液名称": "盐酸滴定液", "标定日期": "2026-12-03", "标定浓度": "0.1002",
        })
        result, msg = solution.run_action(entry["id"], "标定确认")
        assert result is None and "领用编号" in msg

    def test_solution_confirm_blocked_when_claim_unconfirmed(self):
        svc.import_sheet("晚班交接.csv", EVENING)
        b17 = next(e for e in _entries() if e["批次编号"] == "B17")
        claim, _ = svc.create_claim(b17["id"], "标定员甲")
        solution = SolutionService()
        entry, _ = solution.create_entry({
            "溶液名称": "滴定液", "标定日期": "2026-12-03", "标定浓度": "0.1",
            "领用编号": claim["领用编号"],
        })
        result, msg = solution.run_action(entry["id"], "标定确认")
        assert result is None and "尚未确认采用依据" in msg

    def test_confirmed_solution_remains_traceable_after_return(self):
        claim = self._confirmed_claim()
        solution = SolutionService()
        entry, _ = solution.create_entry({
            "溶液名称": "盐酸滴定液", "标定日期": "2026-12-03",
            "标定浓度": "0.1002", "领用编号": claim["领用编号"],
        })
        confirmed, msg = solution.run_action(entry["id"], "标定确认")
        assert confirmed is not None and confirmed["status"] == "已确认"
        svc.return_claim(claim["id"], "补证")
        stored = solution.get_entry(entry["id"])
        # 已确定采用的标定仍须追溯原表行、瓶身号和有效期。
        assert stored["原表行号"] == "2"
        assert stored["瓶身号"] == "B16-A"
        assert stored["有效期限"] == "2027-06-30"
        assert stored["采用依据"]["来源编号"] == "SRC-0001"

    def test_unknown_claim_code_rejected(self):
        solution = SolutionService()
        entry, missing = solution.create_entry({
            "溶液名称": "滴定液", "标定日期": "2026-12-03", "标定浓度": "0.1",
            "领用编号": "LY-9999",
        })
        assert entry is None and missing == ["领用编号"]
