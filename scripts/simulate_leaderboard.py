"""Deterministic synthetic leaderboard simulation for the exposure penalty."""
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.matching.exposure import CompanyProfile, WeightVersion, calculate_exposure_penalty  # noqa: E402


def simulate() -> tuple[Counter[str], int]:
    today = date(2026, 11, 30)
    weights = WeightVersion(exposure_window_days=14, exposure_top_n=5)
    companies = [CompanyProfile(f"虚构企业-{i:02d}", today - timedelta(days=180), "medium") for i in range(8)]
    appearances: Counter[str] = Counter()
    eligible = 0
    for request_no in range(30):
        # Each request has eight candidates, so valid alternatives are available.
        base = {c.company_id: 100 - ((i - request_no % 8) % 8) * 0.3
                for i, c in enumerate(companies)}
        ranked = sorted(
            companies,
            key=lambda c: (
                base[c.company_id] - (calculate_exposure_penalty(
                    appearances[c.company_id], c, weights, today=today
                ) or {}).get("points", 0),
                c.company_id,
            ),
            reverse=True,
        )
        for company in ranked[: weights.exposure_top_n]:
            appearances[company.company_id] += 1
        eligible += 1
    return appearances, eligible


def main() -> None:
    appearances, count = simulate()
    maximum = max(appearances.values())
    total_top_five_placements = count * 5
    ratio = maximum / total_top_five_placements
    lines = [
        "# 曝光惩罚霸榜模拟报告",
        "",
        "使用全部虚构的企业标识与需求序号；每条需求均有 8 家候选企业，存在替代候选。",
        "配置：14 天窗口、前 5 名计数、基础免扣 5 次、每次扣 2 分、上限 20 分。",
        "模拟采用确定性轮换的候选初始匹配分，以惩罚分参与排序；统计全部需求的前 5 名候选位置占比。",
        "",
        f"模拟需求数：{count}",
        f"候选企业数：{len(appearances)}",
        f"最高单企前 5 名次数：{maximum}",
        f"前 5 名总位置数：{total_top_five_placements}",
        f"最高占比：{ratio:.1%}",
        "验收阈值：≤ 40%",
        f"结果：{'PASS' if ratio <= 0.40 else 'FAIL'}",
        "",
        "| 虚构企业 | 前 5 名次数 |",
        "| --- | ---: |",
    ]
    lines.extend(f"| {company} | {appearances[company]} |" for company in sorted(appearances))
    output = ROOT / "reports" / "leaderboard_simulation.md"
    output.parent.mkdir(exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if ratio > 0.40:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
