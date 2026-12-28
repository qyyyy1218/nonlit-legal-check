"""Local command-line entry. No network or customer files."""
import argparse
import json
import sys
from .scope import catalog, suggest


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["doctor"]:
        from .doctor import main as doctor
        return doctor(argv[1:])
    if argv[:1] == ["route-help"]:
        from .route_help import main as run_route_help
        return run_route_help(argv[1:])
    if argv[:1] == ["receipt-handoff"]:
        from .receipt_handoff import main as run_receipt
        return run_receipt(argv[1:])
    if argv[:1] == ["public-zero"]:
        from .scoped_zero import main as scoped_zero
        return scoped_zero(argv[1:])
    if argv[:1] == ["project-map"]:
        from .project_mapping import main as run_project_mapping
        return run_project_mapping(argv[1:])
    if argv[:1] == ["wide"]:
        from .wide import main as run_wide
        return run_wide(argv[1:])
    if argv[:1] == ["routes"]:
        from .routing import main as run_routing
        return run_routing(argv[1:])
    if argv[:1] in (["print-audit"], ["coverage-review"]):
        print("PUBLIC_CORE_FEATURE_NOT_INCLUDED: advanced print / coverage review", file=sys.stderr)
        return 2
    if argv[:1] == ["layout-check"]:
        from .layout import main as run_layout
        return run_layout(argv[1:])
    if argv[:1] == ["technical-review"]:
        from .technical_review import main as technical_review
        return technical_review(argv[1:])
    if argv[:1] == ["manual-public"]:
        from .manual_public import main as manual_public
        return manual_public(argv[1:])
    if argv[:1] == ["office-export"]:
        from .office_export import main as office_export
        return office_export(argv[1:])
    if argv[:1] == ["matrix-auto"]:
        from .matrix_auto import main as run_matrix_auto
        return run_matrix_auto(argv[1:])
    if argv[:1] == ["case-ui"]:
        from .case_import_ui import main as case_ui
        return case_ui(argv[1:])
    if argv[:1] == ["case-stage"]:
        from .case_stage import main as case_stage
        return case_stage(argv[1:])
    if argv[:1] == ["case-import"]:
        from .case_import import main as case_import
        return case_import(argv[1:])
    if argv[:1] == ["mcp"]:
        from .mcp_adapter import main as adapter
        return adapter(argv[1:])
    if argv[:1] == ["batch-review"]:
        from .batch_review import main as run_batch_review
        return run_batch_review(argv[1:])
    if argv[:1] == ["workflow"]:
        from .workflow import main as workflow
        return workflow(argv[1:])
    if argv[:1] == ["excel"]:
        from .excel import main as excel
        return excel(argv[1:])
    if argv[:1] == ["queue"]:
        from .queueplan import main as queue
        return queue(argv[1:])
    if argv[:1] == ["handoff"]:
        from .handoff import main as handoff
        return handoff(argv[1:])
    if argv[:1] == ["proof"]:
        from .proof import main as proof
        return proof(argv[1:])
    if argv[:1] == ["intake"]:
        from .intake import main as intake
        return intake(argv[1:])
    if argv[:1] == ["gui"]:
        from .desktop import main as gui
        return gui(argv[1:])
    if argv[:1] == ["bridge"]:
        from .bridge import main as bridge
        return bridge(argv[1:])
    parser = argparse.ArgumentParser(prog="lzt-review", description="非诉网核助手 · 离线工作台", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="本机离线环境诊断（不安装、不联网）")
    sub.add_parser("workflow", help="拟查、人工复核与工作底稿")
    sub.add_parser("excel", help="单表文本 XLSX 转新 CSV")
    sub.add_parser("queue")
    sub.add_parser("handoff")
    sub.add_parser("proof")
    sub.add_parser("bridge")
    sub.add_parser("gui", help="本机桌面操作界面")
    sub.add_parser("intake", help="原件与实际查询清单录入")
    sub.add_parser("project-map", help="本机事项历史四表映射确认")
    sub.add_parser("receipt-handoff", help="公开原件与回执离线核对")
    sub.add_parser("wide", help="四表及原件树")
    sub.add_parser("routes", help="角色及属地拟查")
    sub.add_parser("route-help", help="已记录的站点指引（只读）")
    sub.add_parser("layout-check", help="匿名布局与证据树复核")
    sub.add_parser("technical-review", help="独立本机字段级机械核验")
    sub.add_parser("manual-public", help="未预置官网单篇材料本机候选")
    sub.add_parser("office-export", help="Word/Excel 私有待核工作底稿")
    sub.add_parser("matrix-auto", help="已导入清单的明确确认自动查询与本机导出（待复核）")
    sub.add_parser("case-ui", help="多表案例本机映射窗口")
    sub.add_parser("case-stage", help="暂存清单核验及二次确认导入新项目")
    sub.add_parser("case-import", help="多表 Excel/CSV 脱敏映射确认与暂存转换")
    sub.add_parser("mcp", help="可选只读 MCP 与商业线索本机导入")
    sub.add_parser("batch-review", help="Explicit local pending-plan batch review; not query permission")
    sub.add_parser("catalog")
    sub.add_parser("graph-demo")
    query = sub.add_parser("suggest", allow_abbrev=False)
    query.add_argument("project")
    query.add_argument("role")
    args = parser.parse_args(argv)
    try:
        if args.command == "catalog":
            data = sorted({(r["project"], r["role"]) for r in catalog()})
        elif args.command == "graph-demo":
            from .graph import demo
            data = {"synthetic": True, "paths_demo": demo(), "legal_conclusion": None}
        else:
            data = suggest(args.project, args.role)
        print(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
        return 3 if args.command == "suggest" else 0
    except (OSError, ValueError, TypeError, ImportError):
        print("STOP: input or package validation failed", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
