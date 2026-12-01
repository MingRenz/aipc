import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

# 定义列明和宽度
COLUMNS = [
    "task_id",
    "tier",
    "category",
    "user_query",
    "required_tools",
    "forbidden_tools",
    "tool_order_deps",
    "expected_order_status",
    "rubrics",
    "initial_orders",
    "expected_tool_args",
]

COLUMN_WIDTHS = {
    "task_id": 10,
    "tier": 12,
    "category": 14,
    "user_query": 42,
    "required_tools": 26,
    "forbidden_tools": 22,
    "tool_order_deps": 28,
    "expected_order_status": 22,
    "rubrics": 48,
    "initial_orders": 42,
    "expected_tool_args": 38,
}

VALID_TIERS = {"golden", "challenge"}


def _cell_str(value) -> str:
    if value is None:
        return ""
    return str(value).replace("\r\n", "\n").strip()


def _split_csv(text: str) -> list[str]:
    if not text:
        return []
    # 兼容中英文逗号和换行
    parts = re.split(r"[,，\n]+", text)
    return [p.strip() for p in parts if p.strip()]


def _split_lines(text: str) -> list[str]:
    if not text:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]

"""将机器可读的 tasks.jsonl 导出为带样式、方便人工维护的 tasks.xlsx。"""
def export_jsonl_to_xlsx(jsonl_path: Path, xlsx_path: Path, force: bool = False) -> None:
    if not jsonl_path.exists():
        print(f"[错误] 未找到源文件: {jsonl_path}")
        sys.exit(1)

    if xlsx_path.exists() and not force:
        print(
            f"[保护拦截] 目标文件 {xlsx_path} 已存在，为防止误覆盖你在 Excel 里的修改，本次导出已取消。\n"
            f"如确认要覆盖，请加上 --force 参数重跑。"
        )
        sys.exit(1)

    tasks = []
    with jsonl_path.open("r", encoding="utf-8") as f:
        for idx, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                tasks.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"[错误] {jsonl_path} 第 {idx} 行 JSON 解析失败: {e}")
                sys.exit(1)

    wb = Workbook()
    ws = wb.active
    ws.title = "tasks"

    # 样式定义
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Microsoft YaHei", size=10, color="1F2937")
    zebra_fill = PatternFill(start_color="F5F8FC", end_color="F5F8FC", fill_type="solid")
    thin_side = Side(style="thin", color="D1D5DB")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # 写入表头
    ws.append(COLUMNS)
    ws.row_dimensions[1].height = 28
    for col_idx, col_name in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
        col_letter = ws.cell(row=1, column=col_idx).column_letter
        ws.column_dimensions[col_letter].width = COLUMN_WIDTHS[col_name]

    # 写入数据行
    for row_idx, task in enumerate(tasks, start=2):
        expected = task.get("expected", {})
        deps_str = "\n".join(f"{a} -> {b}" for a, b in expected.get("tool_order_deps", []))
        status_str = "\n".join(
            f"{k}={v}" for k, v in expected.get("expected_order_status", {}).items()
        )
        rubrics_str = "\n".join(expected.get("rubrics", []))

        initial_orders = task.get("initial_orders")
        initial_orders_str = (
            json.dumps(initial_orders, ensure_ascii=False, indent=2)
            if initial_orders is not None
            else ""
        )

        expected_tool_args = expected.get("expected_tool_args")
        tool_args_str = (
            json.dumps(expected_tool_args, ensure_ascii=False, indent=2)
            if expected_tool_args
            else ""
        )

        row_values = [
            task.get("task_id", ""),
            task.get("tier", ""),
            task.get("category", ""),
            task.get("user_query", ""),
            ", ".join(expected.get("required_tools", [])),
            ", ".join(expected.get("forbidden_tools", [])),
            deps_str,
            status_str,
            rubrics_str,
            initial_orders_str,
            tool_args_str,
        ]
        ws.append(row_values)

        max_lines = max(
            (len(str(v).splitlines()) if str(v) else 1) for v in row_values
        )
        ws.row_dimensions[row_idx].height = max(24, min(160, max_lines * 18 + 8))

        is_zebra = row_idx % 2 == 1
        for col_idx in range(1, len(COLUMNS) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = body_font
            cell.border = cell_border
            horizontal = "center" if col_idx <= 3 else "left"
            cell.alignment = Alignment(horizontal=horizontal, vertical="top", wrap_text=True)
            if is_zebra:
                cell.fill = zebra_fill

    # 冻结表头和 task_id 列 + 开启筛选 + tier 下拉菜单
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:K{max(len(tasks) + 1, 2)}"

    tier_dv = DataValidation(type="list", formula1='"golden,challenge"', allow_blank=False)
    ws.add_data_validation(tier_dv)
    tier_dv.add("B2:B500")

    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(xlsx_path)
    print(f"[导出成功] 共导出 {len(tasks)} 条用例 -> {xlsx_path}")

"""校验人工维护的 tasks.xlsx，全部通过后编译覆盖 tasks.jsonl。"""
def sync_xlsx_to_jsonl(xlsx_path: Path, jsonl_path: Path) -> None:
    if not xlsx_path.exists():
        print(f"[错误] 未找到 Excel 文件: {xlsx_path}")
        sys.exit(1)

    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb["tasks"] if "tasks" in wb.sheetnames else wb.active

    # 读取表头并建立列名映射（允许你在 Excel 里微调列顺序）
    raw_headers = [_cell_str(cell.value) for cell in ws[1]]
    header_map = {name: idx for idx, name in enumerate(raw_headers) if name}
    missing_cols = [c for c in COLUMNS if c not in header_map]
    if missing_cols:
        print(f"[校验失败] Excel 表头缺少必要列: {missing_cols}")
        sys.exit(1)

    tasks = []
    errors = []
    seen_ids = set()

    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        # 跳过整行空白
        if all(_cell_str(v) == "" for v in row):
            continue

        def get(col: str) -> str:
            idx = header_map[col]
            return _cell_str(row[idx]) if idx < len(row) else ""

        task_id = get("task_id")
        tier = get("tier")
        category = get("category")
        user_query = get("user_query")
        row_tag = f"第 {row_idx} 行 [{task_id or '无ID'}]"

        if not task_id:
            errors.append(f"{row_tag}: task_id 不能为空")
        elif task_id in seen_ids:
            errors.append(f"{row_tag}: task_id 重复")
        else:
            seen_ids.add(task_id)

        if tier not in VALID_TIERS:
            errors.append(f"{row_tag}: tier 必须是 {sorted(VALID_TIERS)} 之一，当前为 '{tier}'")
        if not category:
            errors.append(f"{row_tag}: category 不能为空")
        if not user_query:
            errors.append(f"{row_tag}: user_query 不能为空")

        required_tools = _split_csv(get("required_tools"))
        forbidden_tools = _split_csv(get("forbidden_tools"))
        overlap = set(required_tools) & set(forbidden_tools)
        if overlap:
            errors.append(f"{row_tag}: 工具同时出现在必调和禁调中: {sorted(overlap)}")

        # 解析 tool_order_deps（每行 A -> B）
        tool_order_deps = []
        for line in _split_lines(get("tool_order_deps")):
            parts = re.split(r"\s*(?:->|→)\s*", line)
            if len(parts) != 2 or not parts[0] or not parts[1]:
                errors.append(f"{row_tag}: tool_order_deps 格式错误 '{line}'，应为 '工具A -> 工具B'")
            else:
                tool_order_deps.append([parts[0], parts[1]])

        # 解析 expected_order_status（每行 ORD001=已退款）
        expected_order_status = {}
        for line in _split_lines(get("expected_order_status")):
            norm_line = line.replace("＝", "=")
            if "=" not in norm_line:
                errors.append(f"{row_tag}: expected_order_status 格式错误 '{line}'，应为 '订单号=状态'")
                continue
            order_id, status = [p.strip() for p in norm_line.split("=", 1)]
            if not order_id or not status:
                errors.append(f"{row_tag}: expected_order_status 存在空键或空值 '{line}'")
            else:
                expected_order_status[order_id] = status

        # 解析 rubrics
        rubrics = _split_lines(get("rubrics"))
        if not rubrics:
            errors.append(f"{row_tag}: rubrics 至少需要填写 1 条检查项")

        # 解析 initial_orders（留空为 null）
        initial_orders_raw = get("initial_orders")
        initial_orders = None
        if initial_orders_raw:
            try:
                parsed_orders = json.loads(initial_orders_raw)
                if not isinstance(parsed_orders, dict):
                    errors.append(f"{row_tag}: initial_orders 必须是 JSON 对象（字典）")
                else:
                    initial_orders = parsed_orders
            except json.JSONDecodeError as e:
                errors.append(f"{row_tag}: initial_orders JSON 语法错误: {e}")

        # 解析 expected_tool_args（可选）
        tool_args_raw = get("expected_tool_args")
        expected_tool_args = None
        if tool_args_raw:
            try:
                parsed_args = json.loads(tool_args_raw)
                if not isinstance(parsed_args, list):
                    errors.append(f"{row_tag}: expected_tool_args 必须是 JSON 数组")
                else:
                    for item in parsed_args:
                        if (
                            not isinstance(item, dict)
                            or "tool_name" not in item
                            or not isinstance(item.get("args"), dict)
                        ):
                            errors.append(
                                f"{row_tag}: expected_tool_args 每项需包含 'tool_name' 和字典型 'args'"
                            )
                            break
                    else:
                        expected_tool_args = parsed_args
            except json.JSONDecodeError as e:
                errors.append(f"{row_tag}: expected_tool_args JSON 语法错误: {e}")

        expected_obj = {
            "required_tools": required_tools,
            "forbidden_tools": forbidden_tools,
            "tool_order_deps": tool_order_deps,
            "expected_order_status": expected_order_status,
            "rubrics": rubrics,
        }
        if expected_tool_args is not None:
            expected_obj["expected_tool_args"] = expected_tool_args

        tasks.append(
            {
                "task_id": task_id,
                "category": category,
                "tier": tier,
                "user_query": user_query,
                "initial_orders": initial_orders,
                "expected": expected_obj,
            }
        )

    if errors:
        print(f"[校验失败] 共发现 {len(errors)} 处问题，已中止同步（未修改 {jsonl_path}）：")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)

    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("w", encoding="utf-8") as f:
        for task in tasks:
            f.write(json.dumps(task, ensure_ascii=False) + "\n")

    tier_counts = Counter(t["tier"] for t in tasks)
    args_count = sum(1 for t in tasks if "expected_tool_args" in t["expected"])
    print(
        f"[同步成功] 共编译 {len(tasks)} 条用例 -> {jsonl_path}\n"
        f"  分层统计: golden={tier_counts['golden']}, challenge={tier_counts['challenge']} | "
        f"含参数断言用例: {args_count} 条"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="评测集 Excel <-> JSONL 单向同步工具")
    parser.add_argument(
        "action",
        choices=["export", "sync"],
        help="export: 从 JSONL 初次生成 Excel | sync: 校验 Excel 并覆盖生成 JSONL",
    )
    parser.add_argument("--jsonl", default="data/tasks.jsonl", help="JSONL 文件路径")
    parser.add_argument("--xlsx", default="data/tasks.xlsx", help="Excel 文件路径")
    parser.add_argument("--force", action="store_true", help="export 时若 Excel 已存在则强制覆盖")
    args = parser.parse_args()

    if args.action == "export":
        export_jsonl_to_xlsx(Path(args.jsonl), Path(args.xlsx), force=args.force)
    else:
        sync_xlsx_to_jsonl(Path(args.xlsx), Path(args.jsonl))


if __name__ == "__main__":
    main()