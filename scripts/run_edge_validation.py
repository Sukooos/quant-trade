"""
Edge Engineering: Final Validation

Validate the most promising improvements with rigorous Monte Carlo.
Test individual changes AND combinations.
"""

import sys
from pathlib import Path
import json
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.monte_carlo import simulate_from_returns
from src.utils.logger import setup_logging

setup_logging("WARNING")


def load_trades(path: str) -> list[dict]:
    """Load trades from JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_time(ts: str) -> datetime:
    """Parse ISO timestamp."""
    return datetime.fromisoformat(ts.replace("+00:00", ""))


def run_full_mc(r_list: list[float], label: str, n_sims: int = 10000) -> dict:
    """Run comprehensive Monte Carlo analysis."""
    if len(r_list) < 5:
        return {"label": label, "skip": True, "reason": f"Only {len(r_list)} trades"}
    
    result_1pct = simulate_from_returns(
        returns_r=r_list,
        n_sims=n_sims,
        n_trades=200,
        initial_balance=10000.0,
        risk_per_trade=0.01,
        seed=42,
    )
    
    result_2pct = simulate_from_returns(
        returns_r=r_list,
        n_sims=n_sims,
        n_trades=200,
        initial_balance=10000.0,
        risk_per_trade=0.02,
        seed=42,
    )
    
    wins = len([r for r in r_list if r > 0])
    losses = len([r for r in r_list if r <= 0])
    
    return {
        "label": label,
        "n_trades": len(r_list),
        "wins": wins,
        "losses": losses,
        "win_rate": wins / len(r_list),
        "expectancy": sum(r_list) / len(r_list),
        "1pct": {
            "p_ruin": result_1pct.probability_of_ruin,
            "p_dd25": result_1pct.probability_drawdown_gt(0.25),
            "p_dd30": result_1pct.probability_drawdown_gt(0.30),
            "p_dd50": result_1pct.probability_drawdown_gt(0.50),
            "median_eq": result_1pct.median_final_equity,
            "median_dd": result_1pct.median_max_drawdown,
            "p5_eq": result_1pct.equity_percentiles[5],
            "p95_eq": result_1pct.equity_percentiles[95],
        },
        "2pct": {
            "p_ruin": result_2pct.probability_of_ruin,
            "p_dd25": result_2pct.probability_drawdown_gt(0.25),
            "p_dd30": result_2pct.probability_drawdown_gt(0.30),
            "p_dd50": result_2pct.probability_drawdown_gt(0.50),
            "median_eq": result_2pct.median_final_equity,
            "median_dd": result_2pct.median_max_drawdown,
            "p5_eq": result_2pct.equity_percentiles[5],
            "p95_eq": result_2pct.equity_percentiles[95],
        },
    }


def print_result(res: dict):
    """Print Monte Carlo result table."""
    if res.get("skip"):
        print(f"  SKIPPED: {res.get('reason')}")
        return
    
    print(f"  Trades: {res['n_trades']} ({res['wins']}W / {res['losses']}L)")
    print(f"  Win Rate: {res['win_rate']:.1%}")
    print(f"  Expectancy: {res['expectancy']:.4f}R")
    print()
    print(f"  {'Metric':<20} {'1% Risk':<15} {'2% Risk':<15}")
    print(f"  {'-'*50}")
    print(f"  {'P(Ruin)':<20} {res['1pct']['p_ruin']:.2%}{'':<8} {res['2pct']['p_ruin']:.2%}")
    print(f"  {'P(DD > 25%)':<20} {res['1pct']['p_dd25']:.2%}{'':<8} {res['2pct']['p_dd25']:.2%}")
    print(f"  {'P(DD > 30%)':<20} {res['1pct']['p_dd30']:.2%}{'':<8} {res['2pct']['p_dd30']:.2%}")
    print(f"  {'Median Drawdown':<20} {res['1pct']['median_dd']:.1%}{'':<9} {res['2pct']['median_dd']:.1%}")
    print(f"  {'Median Equity':<20} {res['1pct']['median_eq']:,.0f}{'':<9} {res['2pct']['median_eq']:,.0f}")
    print(f"  {'5th % Equity':<20} {res['1pct']['p5_eq']:,.0f}{'':<9} {res['2pct']['p5_eq']:,.0f}")
    print(f"  {'95th % Equity':<20} {res['1pct']['p95_eq']:,.0f}{'':<9} {res['2pct']['p95_eq']:,.0f}")


def compare_results(baseline: dict, modified: dict):
    """Compare and assess improvement."""
    print()
    print("  ASSESSMENT (vs Baseline at 1% risk):")
    
    # Tail risk
    dd25_delta = modified["1pct"]["p_dd25"] - baseline["1pct"]["p_dd25"]
    dd30_delta = modified["1pct"]["p_dd30"] - baseline["1pct"]["p_dd30"]
    
    if dd25_delta < -0.05:
        print(f"  ✓ P(DD>25%) reduced by {-dd25_delta:.1%} (SIGNIFICANT)")
    elif dd25_delta < 0:
        print(f"  ✓ P(DD>25%) reduced by {-dd25_delta:.1%}")
    else:
        print(f"  ✗ P(DD>25%) increased by {dd25_delta:.1%}")
    
    # Expectancy
    exp_delta = modified["expectancy"] - baseline["expectancy"]
    if exp_delta > 0.05:
        print(f"  ✓ Expectancy improved by {exp_delta:.4f}R (SIGNIFICANT)")
    elif exp_delta > 0:
        print(f"  ✓ Expectancy improved by {exp_delta:.4f}R")
    else:
        print(f"  ✗ Expectancy decreased by {-exp_delta:.4f}R")
    
    # Median equity
    eq_delta = modified["1pct"]["median_eq"] - baseline["1pct"]["median_eq"]
    eq_pct = eq_delta / baseline["1pct"]["median_eq"]
    if eq_pct > 0.05:
        print(f"  ✓ Median equity improved by {eq_pct:.1%}")
    elif eq_pct > 0:
        print(f"  ✓ Median equity improved by {eq_pct:.1%}")
    else:
        print(f"  ✗ Median equity decreased by {-eq_pct:.1%}")
    
    # Final verdict
    improved_tail = dd25_delta < 0
    improved_exp = exp_delta > 0
    improved_eq = eq_delta > 0
    
    print()
    if improved_tail and improved_exp and improved_eq:
        print("  >>> VERDICT: STRONG KEEP <<<")
        return "STRONG_KEEP"
    elif improved_tail and (improved_exp or improved_eq):
        print("  >>> VERDICT: KEEP (tail risk improved) <<<")
        return "KEEP"
    elif improved_exp and improved_eq and dd25_delta < 0.05:
        print("  >>> VERDICT: KEEP (expectancy improved, tail stable) <<<")
        return "KEEP"
    else:
        print("  >>> VERDICT: REJECT <<<")
        return "REJECT"


def main():
    trades_file = "reports/backtest_20251226_152628_trades.json"
    trades = load_trades(trades_file)
    
    print("=" * 70)
    print("EDGE ENGINEERING: FINAL VALIDATION")
    print("=" * 70)
    print(f"Source: {trades_file}")
    print(f"N simulations: 10,000")
    print(f"Trades per sim: 200")
    print()
    
    # === BASELINE ===
    print("=" * 70)
    print("BASELINE (All Trades)")
    print("=" * 70)
    baseline_r = [float(t["pnl_r"]) for t in trades]
    baseline = run_full_mc(baseline_r, "Baseline")
    print_result(baseline)
    
    results = {"Baseline": baseline}
    
    # === FILTER 1: WEEKDAYS ONLY ===
    print()
    print("=" * 70)
    print("FILTER 1: WEEKDAYS ONLY (Mon-Fri entries)")
    print("=" * 70)
    
    weekday_trades = [t for t in trades if parse_time(t["entry_time"]).strftime("%A") not in ["Saturday", "Sunday"]]
    weekday_r = [float(t["pnl_r"]) for t in weekday_trades]
    
    weekday_result = run_full_mc(weekday_r, "Weekdays")
    print_result(weekday_result)
    v1 = compare_results(baseline, weekday_result)
    results["Weekdays"] = weekday_result
    
    # === FILTER 2: SKIP AFTER 2 LOSSES ===
    print()
    print("=" * 70)
    print("FILTER 2: SKIP TRADE AFTER 2 CONSECUTIVE LOSSES")
    print("=" * 70)
    
    skip_r = []
    loss_streak = 0
    for t in trades:
        r = float(t["pnl_r"])
        if loss_streak >= 2:
            if r < 0:
                loss_streak += 1
            else:
                loss_streak = 0
            continue
        skip_r.append(r)
        if r < 0:
            loss_streak += 1
        else:
            loss_streak = 0
    
    skip_result = run_full_mc(skip_r, "Skip After 2L")
    print_result(skip_result)
    v2 = compare_results(baseline, skip_result)
    results["Skip2L"] = skip_result
    
    # === FILTER 3: TIME-EXIT AT 72H ===
    print()
    print("=" * 70)
    print("FILTER 3: TIME-BASED EXIT (72h → break-even)")
    print("=" * 70)
    
    time_exit_r = []
    for t in trades:
        duration = float(t["duration_hours"])
        r = float(t["pnl_r"])
        if duration > 72 and r < 0:
            time_exit_r.append(0.0)  # BE exit
        else:
            time_exit_r.append(r)
    
    time_exit_result = run_full_mc(time_exit_r, "Time Exit 72h")
    print_result(time_exit_result)
    v3 = compare_results(baseline, time_exit_result)
    results["TimeExit72h"] = time_exit_result
    
    # === COMBINED: WEEKDAYS + SKIP 2L ===
    print()
    print("=" * 70)
    print("COMBINED: WEEKDAYS + SKIP AFTER 2L")
    print("=" * 70)
    
    combined_r = []
    loss_streak = 0
    for t in trades:
        day = parse_time(t["entry_time"]).strftime("%A")
        if day in ["Saturday", "Sunday"]:
            continue
        
        r = float(t["pnl_r"])
        if loss_streak >= 2:
            if r < 0:
                loss_streak += 1
            else:
                loss_streak = 0
            continue
        
        combined_r.append(r)
        if r < 0:
            loss_streak += 1
        else:
            loss_streak = 0
    
    combined_result = run_full_mc(combined_r, "Weekdays + Skip2L")
    print_result(combined_result)
    v4 = compare_results(baseline, combined_result)
    results["Combined1"] = combined_result
    
    # === COMBINED: WEEKDAYS + TIME EXIT ===
    print()
    print("=" * 70)
    print("COMBINED: WEEKDAYS + TIME EXIT 72h")
    print("=" * 70)
    
    combined2_r = []
    for t in trades:
        day = parse_time(t["entry_time"]).strftime("%A")
        if day in ["Saturday", "Sunday"]:
            continue
        
        duration = float(t["duration_hours"])
        r = float(t["pnl_r"])
        if duration > 72 and r < 0:
            combined2_r.append(0.0)
        else:
            combined2_r.append(r)
    
    combined2_result = run_full_mc(combined2_r, "Weekdays + TimeExit")
    print_result(combined2_result)
    v5 = compare_results(baseline, combined2_result)
    results["Combined2"] = combined2_result
    
    # === FINAL SUMMARY ===
    print()
    print("=" * 70)
    print("FINAL SUMMARY TABLE")
    print("=" * 70)
    print()
    
    header = f"{'Filter':<25} {'Trades':<8} {'WR':<8} {'Exp R':<10} {'P(DD>25%)':<12} {'Med Eq':<12}"
    print(header)
    print("-" * 75)
    
    for name, res in results.items():
        if res.get("skip"):
            continue
        print(f"{name:<25} {res['n_trades']:<8} {res['win_rate']:.1%}   {res['expectancy']:+.4f}   {res['1pct']['p_dd25']:.1%}        {res['1pct']['median_eq']:>10,.0f}")
    
    print()
    print("=" * 70)
    print("RECOMMENDED IMPLEMENTATION")
    print("=" * 70)
    print()
    
    # Find best result
    best_name = None
    best_score = 0
    
    for name, res in results.items():
        if name == "Baseline" or res.get("skip"):
            continue
        
        # Score: lower DD risk + higher expectancy
        score = (
            (baseline["1pct"]["p_dd25"] - res["1pct"]["p_dd25"]) * 100 +  # DD reduction weight
            (res["expectancy"] - baseline["expectancy"]) * 50 +  # Expectancy improvement
            (res["1pct"]["median_eq"] - baseline["1pct"]["median_eq"]) / 100  # Equity improvement
        )
        
        if score > best_score:
            best_score = score
            best_name = name
    
    if best_name:
        best = results[best_name]
        print(f"SINGLE BEST IMPROVEMENT: {best_name}")
        print()
        print("Quantified Impact:")
        print(f"  - Trades: {baseline['n_trades']} → {best['n_trades']}")
        print(f"  - Win Rate: {baseline['win_rate']:.1%} → {best['win_rate']:.1%}")
        print(f"  - Expectancy: {baseline['expectancy']:.4f}R → {best['expectancy']:.4f}R")
        print(f"  - P(DD>25%): {baseline['1pct']['p_dd25']:.1%} → {best['1pct']['p_dd25']:.1%}")
        print(f"  - Median DD: {baseline['1pct']['median_dd']:.1%} → {best['1pct']['median_dd']:.1%}")
        print(f"  - Median Equity: {baseline['1pct']['median_eq']:,.0f} → {best['1pct']['median_eq']:,.0f}")
        print()
        print("Implementation:")
        
        if "Weekdays" in best_name:
            print("  1. Add weekday filter: skip entries on Saturday/Sunday")
        if "Skip2L" in best_name:
            print("  2. Add loss-streak cooldown: skip 1 trade after 2 consecutive losses")
        if "TimeExit" in best_name:
            print("  3. Add time-based exit: close at break-even if position > 72h")
    
    print()
    print("NEXT STEP TO TEST:")
    print("  - Implement break-even stop mechanism in backtest engine")
    print("  - Requires candle-level simulation to validate 0.5R touch rate")
    print("  - If 30% of losers truly touched 0.5R profit before SL, this is the best edge")


if __name__ == "__main__":
    main()
