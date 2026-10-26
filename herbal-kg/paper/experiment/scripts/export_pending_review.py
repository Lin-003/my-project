"""B 步：导出待补审清单为 Excel（与既有审核表同构，前 8 列含义完全一致）。"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[3]
GOLD = ROOT / "论文研究" / "experiment" / "gold"
OUT_PATH = ROOT / "随机药材性质关系审核_待补审490例.xlsx"

HEADERS = [
    "序号", "药材名称", "关系", "药材性质", "相关来源", "来源原文",
    "人工审核结论", "审核备注", "审核来源", "原表位置",
]
WIDTHS = [8, 18, 18, 32, 38, 72, 20, 40, 26, 22]

REASON_LABEL = {
    "never_reviewed": "从未审核",
    "has_row_no_verdict": "原表有行未判定",
}


def main() -> None:
    doc = json.loads((GOLD / "_pending_review_v1.json").read_text(encoding="utf-8"))
    pending = doc["pending"]
    print(f"待补审 {len(pending)} 条")

    rows = []
    for item in pending:
        reason = item["reason"]
        obs = item["obs"]
        herb, prop = item["key"]
        if reason == "never_reviewed":
            source = obs["source"]
            excerpt = obs["excerpt"]
            origin = ""
        else:
            source = obs.get("source", "")
            excerpt = obs.get("excerpt", "")
            origin = f"{obs.get('workbook_fix', '')} 第 {obs.get('seq', '?')} 行"
        rows.append({
            "herb": herb, "prop": prop, "source": source, "excerpt": excerpt,
            "reason": reason, "origin": origin,
        })

    # 未审核在前，同来源内按药材名排序，便于标注时对照同药材的其他关系
    rows.sort(key=lambda r: (r["reason"] != "never_reviewed", r["herb"], r["prop"]))

    wb = Workbook()
    ws = wb.active
    ws.title = "药材性质抽样审核"
    ws.append(HEADERS)
    for i, r in enumerate(rows, start=1):
        ws.append([
            i, r["herb"], "HAS_PROPERTY", r["prop"], r["source"], r["excerpt"],
            "", "",
            REASON_LABEL[r["reason"]], r["origin"],
        ])

    header_fill = PatternFill("solid", fgColor="D9EAD3")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:J{len(rows) + 1}"
    for i, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[1].height = 28
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        ws.row_dimensions[row[0].row].height = 54

    # 判定列下拉，避免手输错字导致机器吸收失败
    dv = DataValidation(
        type="list",
        formula1='"正确,错误，已更正"',
        allow_blank=True,
        showDropDown=False,
        errorTitle="填写格式",
        error="请选择「正确」或「错误，已更正」；留空视为未审核。",
    )
    ws.add_data_validation(dv)
    dv.add(f"G2:G{len(rows) + 1}")

    # 说明表
    info = wb.create_sheet("填写说明")
    lines = [
        ("本草纲目药材性质关系 · 待补审清单填写说明", ""),
        ("", ""),
        ("本文件用途", "补齐人工审核覆盖，使「药材-性味」关系达到全覆盖金标准。"),
        ("待审条数", f"{len(rows)} 条 = 从未审核 {sum(1 for r in rows if r['reason'] == 'never_reviewed')} 条"
                     f" + 原表有行未判定 {sum(1 for r in rows if r['reason'] == 'has_row_no_verdict')} 条"),
        ("另有第三表", "「需人工定位」表中 14 条是上一轮已判定、但更正值无法在原文定位的记录，需单独处理。"),
        ("", ""),
        ("怎么填", ""),
        ("第 7 列 人工审核结论", "下拉选择。判断「药材性质」是否与本条原文的性味主述相符。"),
        ("  · 正确", "该性味关系成立，直接选「正确」，备注可留空。"),
        ("  · 错误，已更正", "关系不成立，选此项，并在第 8 列写出正确性质。"),
        ("", ""),
        ("★ 硬性规则（务必遵守）", ""),
        ("1", "第 8 列写出的「正确性质」必须是第 6 列来源原文中【逐字连续出现】的片段。"),
        ("", "  不得改写、不得补字、不得换成近义字。反例：原文「酸，寒，无毒」写成「酸，冷，无毒」——冷≠寒，机器将无法定位。"),
        ("", "  上一轮已有 13 条因这种改写而无法录入 BIO，只能返工。"),
        ("2", "逐行填满，不要留空——留空一律按「未审核」处理，无法计入金标。"),
        ("3", "判定依据只看「来源原文」列，不要引入外部资料，保证与原文可回溯。"),
        ("4", "「药材性质」列是自动抽取结果，可能被截断（如原文「甘，微寒，无毒」被抽成「甘」）、"),
        ("", "  或误取《别录》等别家异说、或误取同栏目附药，这正是要判断的对象。"),
        ("5", "第 9、10 列（审核来源、原表位置）由系统生成，请勿修改，用于回溯。"),
        ("", ""),
        ("常见错误类型", ""),
        ("性味截断/残缺", "漏记寒热温凉或毒性。"),
        ("误取别家异说", "取《别录》或某家之说，而非本条主述气味。"),
        ("误取同栏附药", "取到同栏目下另一味药的气味。"),
        ("", ""),
        ("审核人", ""),
        ("审核日期", ""),
    ]
    for a, b in lines:
        info.append([a, b])
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 96
    info["A1"].font = Font(bold=True, size=13)
    for row in info.iter_rows(min_row=1, max_row=len(lines)):
        row[0].font = Font(bold=(row[0].row in (1, 3, 5, 6, 8, 12, 19, 24)))
        for cell in row[1:]:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for r in (20, 21):
        info.cell(row=r, column=2).fill = PatternFill("solid", fgColor="FCE4D6")
    info.cell(row=len(lines) - 1, column=2).fill = PatternFill("solid", fgColor="FFF2CC")
    info.cell(row=len(lines), column=2).fill = PatternFill("solid", fgColor="FFF2CC")

    # 第三表：上一轮已判定但无法在原文定位的记录
    rep_path = GOLD / "corrected_bio_v2_change_report.json"
    if rep_path.exists():
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        fixes = rep.get("unresolved", [])
        if fixes:
            ws3 = wb.create_sheet("需人工定位")
            ws3.append(["序号", "记录号", "药材名称", "原性质（自动抽取）",
                        "审核给的更正值", "来源", "问题", "原文相关片段", "请填写：原文逐字性质"])
            for i, u in enumerate(fixes, start=1):
                ws3.append([
                    i, u.get("relation_id", ""), u.get("herb", ""),
                    u.get("property_original", ""), u.get("property_gold", ""),
                    u.get("source", ""), u.get("reason", ""),
                    u.get("section_context", ""), "",
                ])
            for cell in ws3[1]:
                cell.fill = PatternFill("solid", fgColor="F8CBAD")
                cell.font = Font(bold=True)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws3.freeze_panes = "A2"
            for i, w in enumerate([8, 12, 16, 26, 26, 40, 34, 60, 26], start=1):
                ws3.column_dimensions[get_column_letter(i)].width = w
            for row in ws3.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
            print(f"  第三表「需人工定位」: {len(fixes)} 条")

    wb.save(OUT_PATH)
    print(f"已写入: {OUT_PATH}")
    print(f"  工作表: {wb.sheetnames}")
    print(f"  数据行: {len(rows)}")

    # 自检：回读确认
    from openpyxl import load_workbook
    chk = load_workbook(OUT_PATH, read_only=True, data_only=True)
    ws2 = chk["药材性质抽样审核"]
    got = [r for r in ws2.iter_rows(min_row=2, values_only=True) if r[0] is not None]
    print(f"  回读数据行: {len(got)}  {'OK' if len(got) == len(rows) else '不一致'}")
    print(f"  表头: {[c.value for c in chk['药材性质抽样审核'][1]]}")
    print(f"  首行样例: {got[0][:6]}")
    chk.close()


if __name__ == "__main__":
    main()
