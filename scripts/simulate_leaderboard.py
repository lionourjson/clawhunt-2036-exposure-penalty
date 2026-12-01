"""Deterministic synthetic leaderboard simulation: control run vs. exposure penalty.

Metric (acceptance criterion 3): for each company, the number of demands whose
top five contains it, divided by the number of demands. The share of all
top-five placements is shown for reference only: a company appears at most once
per demand, so that share can never exceed 1/5 = 20%.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.matching.exposure import (  # noqa: E402
    CompanyProfile,
    MatchResult,
    WeightVersion,
    apply_exposure_penalty,
)

TODAY = date(2026, 11, 30)
DEMANDS = 30
TOP = 5
THRESHOLD = 0.40
SEED = 2036
SWEEP_SEEDS = range(200)
JITTER = 1.0
STRONG_BASES = (100.0, 99.0, 98.0, 97.0, 96.0)
OTHER_BASES = tuple(93.0 - 0.5 * i for i in range(15))  # 93.0 down to 86.0
SMALL = {"虚构企业-05", "虚构企业-11"}
NEW = {"虚构企业-08", "虚构企业-14"}
WEIGHTS = WeightVersion(exposure_window_days=14, exposure_top_n=TOP)


@dataclass(frozen=True)
class SimulationRun:
    appearances: dict[str, int]
    top_lists: list[list[str]]
    penalty_entries: list[dict]

    @property
    def max_demand_share(self) -> float:
        return max(self.appearances.values()) / len(self.top_lists)


def candidates(extra_gap: float = 0.0) -> list[tuple[CompanyProfile, float]]:
    """20 fictional companies; the first five are clearly stronger."""
    bases = STRONG_BASES + tuple(b - extra_gap for b in OTHER_BASES)
    result = []
    for index, base in enumerate(bases):
        name = f"虚构企业-{index:02d}"
        joined = TODAY - timedelta(days=30 if name in NEW else 365)
        band = "small" if name in SMALL else "medium"
        result.append((CompanyProfile(name, joined, band), base))
    return result


def demand_scores(seed: int, extra_gap: float = 0.0) -> list[dict[str, float]]:
    """Per-demand base scores; identical input for the control and penalty runs."""
    rng = random.Random(seed)
    pool = candidates(extra_gap)
    return [
        {p.company_id: base + rng.uniform(-JITTER, JITTER) for p, base in pool}
        for _ in range(DEMANDS)
    ]


def rank(base_scores, exposure_counts, *, penalize: bool) -> list[MatchResult]:
    """Rank one demand, using exposure counts accumulated before it."""
    results = []
    for profile, _ in candidates():
        result = MatchResult(profile.company_id, base_scores[profile.company_id])
        if penalize:
            apply_exposure_penalty(
                result, exposure_counts[profile.company_id], profile, WEIGHTS, today=TODAY
            )
        results.append(result)
    return sorted(results, key=lambda r: (-r.score, r.company_id))


def simulate(*, penalize: bool, seed: int = SEED, extra_gap: float = 0.0) -> SimulationRun:
    # All demands fall inside one 14-day window, so every exposure stays counted.
    counts: Counter[str] = Counter()
    top_lists, entries = [], []
    for base_scores in demand_scores(seed, extra_gap):
        top = rank(base_scores, counts, penalize=penalize)[:TOP]
        top_lists.append([r.company_id for r in top])
        entries.extend(p for r in top for p in r.penalties)
        counts.update(top_lists[-1])
    appearances = {p.company_id: counts[p.company_id] for p, _ in candidates()}
    return SimulationRun(appearances, top_lists, entries)


def verdict(share: float) -> str:
    return "PASS" if share <= THRESHOLD else "FAIL"


def build_report() -> str:
    control = simulate(penalize=False)
    penalized = simulate(penalize=True)
    placements = DEMANDS * TOP
    lines = [
        "# 曝光惩罚霸榜模拟报告",
        "",
        "全部企业与需求均为虚构数据。由 `python scripts/simulate_leaderboard.py` 生成。",
        "",
        "## 构造",
        "",
        f"- {DEMANDS} 条需求，每条 20 家候选，取前 {TOP} 名，所以每条需求有 15 家未入选的替代候选。",
        "- 虚构企业-00 至 04 是固定强候选，基础分 100、99、98、97、96；其余 15 家为 93.0 至 86.0，每档差 0.5。",
        f"- 每条需求对每家基础分加 ±{JITTER:g} 以内的固定种子随机扰动（种子 {SEED}），不按需求序号轮转。",
        "- 虚构企业-05、11 为小型企业；虚构企业-08、14 为入会 30 天的新会员。",
        "- 权重：14 天窗口，前 5 名计数，免扣 5 次（新会员或小型企业 8 次），超出每次扣 2 分，上限 20 分。",
        "- 30 条需求都在同一个 14 天窗口内；每条排序只使用它之前累计的曝光次数。",
        "- 对照组与惩罚组使用完全相同的逐需求基础分，唯一差别是是否调用 `apply_exposure_penalty`。",
        "",
        "## 采用口径",
        "",
        "**验收指标 = 某企业进入前 5 名的需求数 ÷ 需求总数（30），取全部企业中的最大值；≤ 40% 即最多 12 条。**",
        "",
        "上一版用的是“单企前 5 名次数 ÷ 全部前 5 名位置数（150）”，本版不再用它判定。",
        "原因：同一企业在一条需求里最多占 1 个位置，该占比最高只能是 30/150 = 20%，"
        "即使一家企业每次都上榜也不会超过 40%，无法分辨是否霸榜。下表仍列出它，仅供对照。",
        "",
        "## 结果对照",
        "",
        "| 指标 | 不加惩罚（对照） | 加惩罚 |",
        "| --- | ---: | ---: |",
    ]
    a, b = max(control.appearances.values()), max(penalized.appearances.values())
    lines += [
        f"| 单企最多进入前 5 名的需求数 | {a}/{DEMANDS} | {b}/{DEMANDS} |",
        f"| 最高需求占比（验收指标） | {control.max_demand_share:.1%} | {penalized.max_demand_share:.1%} |",
        f"| 阈值 ≤ 40% | {verdict(control.max_demand_share)} | {verdict(penalized.max_demand_share)} |",
        f"| 参考：最高位置占比（上限 20%） | {a / placements:.1%} | {b / placements:.1%} |",
        f"| 进过前 5 名的企业数 | {sum(v > 0 for v in control.appearances.values())} | "
        f"{sum(v > 0 for v in penalized.appearances.values())} |",
        "",
        "## 逐企业对照",
        "",
        "| 虚构企业 | 中心基础分 | 画像 | 对照：需求数（占比） | 惩罚：需求数（占比） |",
        "| --- | ---: | --- | ---: | ---: |",
    ]
    for profile, base in candidates():
        name = profile.company_id
        kind = "小型" if name in SMALL else "新会员" if name in NEW else "普通"
        x, y = control.appearances[name], penalized.appearances[name]
        lines.append(
            f"| {name} | {base:.1f} | {kind} | {x}（{x / DEMANDS:.1%}） | {y}（{y / DEMANDS:.1%}） |"
        )

    shares = [simulate(penalize=True, seed=s).max_demand_share for s in SWEEP_SEEDS]
    controls = [simulate(penalize=False, seed=s).max_demand_share for s in SWEEP_SEEDS]
    lines += [
        "",
        "## 换种子复核",
        "",
        f"上面的主结果（种子 {SEED}，取工单号）为 {penalized.max_demand_share:.1%}，"
        "阈值为 40%，每多 1 条需求占比增加 3.3 个百分点。换种子后并非每组都达标，分布如下。",
        "",
        f"种子 0 至 {len(shares) - 1} 共 {len(shares)} 组，构造其余部分不变：",
        "",
        f"- 对照组最高需求占比范围：{min(controls):.1%} 至 {max(controls):.1%}",
        f"- 惩罚组最高需求占比范围：{min(shares):.1%} 至 {max(shares):.1%}",
        f"- 惩罚组超过 40% 的组数：{sum(s > THRESHOLD for s in shares)}/{len(shares)}",
        "",
        "## 适用边界：强弱分差",
        "",
        f"把 15 家非强候选的基础分整体再下调（种子 {SEED}）。惩罚最多扣 20 分，"
        "分差越大，替代候选越难超过强候选。",
        "",
        "| 额外下调 | 第 1 名与最强替代候选的中心分差 | 惩罚组最高需求占比 | 结果 |",
        "| ---: | ---: | ---: | --- |",
    ]
    for gap in (0, 2, 4, 6, 8, 10, 15, 20, 25):
        share = simulate(penalize=True, extra_gap=gap).max_demand_share
        lines.append(f"| {gap} | {7 + gap} | {share:.1%} | {verdict(share)} |")
    lines += [
        "",
        "结论只对上述构造成立：40% 不是惩罚公式在任意分数分布下的保证。"
        "上表中 FAIL 的行表示，在该分差下，按本单给定的公式与参数达不到 40%。",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    report = build_report()
    output = ROOT / "reports" / "leaderboard_simulation.md"
    output.parent.mkdir(exist_ok=True)
    output.write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report, end="")
    if simulate(penalize=True).max_demand_share > THRESHOLD:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
