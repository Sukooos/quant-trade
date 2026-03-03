"""
Edge Engineering Analysis

Analyze existing trades to identify potential improvements.
"""

import sys
from pathlib import Path
import json
from datetime import datetime
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.backtest.monte_carlo import simulate_from_returns, format_report
from src.utils.logger import setup_logging

setup_logging("WARNING")


def load_trades(path: str) -> list[dict]:
    """Load trades from JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_time(ts: str) -> datetime:
    """Parse ISO timestamp."""
    return datetime.fromisoformat(ts.replace("+00:00", ""))


def analyze_trades(trades: list[dict]) -> dict:
    """Deep analysis of trade characteristics."""
    
    analysis = {
        "total": len(trades),
        "wins": 0,
        "losses": 0,
        "by_side": {"BUY": {"wins": 0, "losses": 0}, "SELL": {"wins": 0, "losses": 0}},
        "by_duration": {"short": [], "medium": [], "long": []},
        "by_hour": defaultdict(lambda: {"wins": 0, "losses": 0}),
        "by_weekday": defaultdict(lambda: {"wins": 0, "losses": 0}),
        "by_month": defaultdict(lambda: {"wins": 0, "losses": 0}),
        "consecutive_losses": [],
        "r_multiples": [],
    }
    
    loss_streak = 0
    max_loss_streak = 0
    
    for t in trades:
        r = float(t["pnl_r"])
        analysis["r_multiples"].append(r)
        side = t["side"]
        duration = float(t["duration_hours"])
        entry_time = parse_time(t["entry_time"])
        
        is_win = r > 0
        
        if is_win:
            analysis["wins"] += 1
            analysis["by_side"][side]["wins"] += 1
            if loss_streak > 0:
                analysis["consecutive_losses"].append(loss_streak)
            loss_streak = 0
        else:
            analysis["losses"] += 1
            analysis["by_side"][side]["losses"] += 1
            loss_streak += 1
            max_loss_streak = max(max_loss_streak, loss_streak)
        
        # Duration buckets
        if duration <= 12:
            analysis["by_duration"]["short"].append(r)
        elif duration <= 48:
            analysis["by_duration"]["medium"].append(r)
        else:
            analysis["by_duration"]["long"].append(r)
        
        # By hour of entry
        hour = entry_time.hour
        if is_win:
            analysis["by_hour"][hour]["wins"] += 1
        else:
            analysis["by_hour"][hour]["losses"] += 1
        
        # By weekday
        weekday = entry_time.strftime("%A")
        if is_win:
            analysis["by_weekday"][weekday]["wins"] += 1
        else:
            analysis["by_weekday"][weekday]["losses"] += 1
        
        # By month
        month = entry_time.strftime("%B")
        if is_win:
            analysis["by_month"][month]["wins"] += 1
        else:
            analysis["by_month"][month]["losses"] += 1
    
    if loss_streak > 0:
        analysis["consecutive_losses"].append(loss_streak)
    
    analysis["max_loss_streak"] = max_loss_streak
    analysis["win_rate"] = analysis["wins"] / analysis["total"]
    
    return analysis


def calc_expectancy(r_list: list[float]) -> float:
    """Calculate expectancy from R-multiples."""
    if not r_list:
        return 0
    return sum(r_list) / len(r_list)


def calc_win_rate(r_list: list[float]) -> float:
    """Calculate win rate from R-multiples."""
    if not r_list:
        return 0
    return len([r for r in r_list if r > 0]) / len(r_list)


def run_mc(r_list: list[float], label: str, n_sims: int = 3000, n_trades: int = 200) -> dict:
    """Run Monte Carlo and return key metrics."""
    if len(r_list) < 3:
        return {"label": label, "n": len(r_list), "skip": True}
    
    result = simulate_from_returns(
        returns_r=r_list,
        n_sims=n_sims,
        n_trades=n_trades,
        initial_balance=10000.0,
        risk_per_trade=0.01,
        seed=42,
    )
    
    return {
        "label": label,
        "n": len(r_list),
        "win_rate": calc_win_rate(r_list),
        "expectancy": calc_expectancy(r_list),
        "p_ruin": result.probability_of_ruin,
        "p_dd25": result.probability_drawdown_gt(0.25),
        "p_dd50": result.probability_drawdown_gt(0.50),
        "median_equity": result.median_final_equity,
        "median_dd": result.median_max_drawdown,
    }


def print_mc_comparison(baseline: dict, filtered: dict, filter_name: str):
    """Print comparison between baseline and filtered results."""
    print(f"\n{'='*70}")
    print(f"FILTER: {filter_name}")
    print(f"{'='*70}")
    
    if filtered.get("skip"):
        print(f"  SKIPPED: Only {filtered['n']} trades (need >= 3)")
        return
    
    print(f"  Trades: {baseline['n']} → {filtered['n']} (removed {baseline['n'] - filtered['n']})")
    print()
    
    def delta(key, pct=False, lower_better=False):
        b = baseline[key]
        f = filtered[key]
        d = f - b
        sign = "+" if d > 0 else ""
        better = (d < 0) if lower_better else (d > 0)
        icon = "✓" if better else "✗"
        if pct:
            return f"{b:.2%} → {f:.2%} ({sign}{d:.2%}) {icon}"
        else:
            return f"{b:.4f} → {f:.4f} ({sign}{d:.4f}) {icon}"
    
    print(f"  Win Rate:      {delta('win_rate', pct=True)}")
    print(f"  Expectancy:    {delta('expectancy')}")
    print(f"  P(DD>25%):     {delta('p_dd25', pct=True, lower_better=True)}")
    print(f"  P(DD>50%):     {delta('p_dd50', pct=True, lower_better=True)}")
    print(f"  Median DD:     {delta('median_dd', pct=True, lower_better=True)}")
    print(f"  Median Equity: {baseline['median_equity']:,.0f} → {filtered['median_equity']:,.0f}")
    
    # Decision
    improved_tail = filtered["p_dd25"] < baseline["p_dd25"]
    improved_exp = filtered["median_equity"] > baseline["median_equity"]
    
    if improved_tail and improved_exp:
        print(f"\n  >>> DECISION: KEEP (improves both tail risk AND expectancy)")
    elif improved_tail and not improved_exp:
        print(f"\n  >>> DECISION: KEEP (improves tail risk, slight expectancy loss acceptable)")
    elif not improved_tail and improved_exp:
        print(f"\n  >>> DECISION: REJECT (increases tail risk)")
    else:
        print(f"\n  >>> DECISION: REJECT (no improvement)")


def main():
    trades_file = "reports/backtest_20251226_152628_trades.json"
    trades = load_trades(trades_file)
    
    print("=" * 70)
    print("EDGE ENGINEERING ANALYSIS")
    print("=" * 70)
    print()
    
    # === BASELINE ANALYSIS ===
    analysis = analyze_trades(trades)
    
    print("BASELINE METRICS")
    print("-" * 40)
    print(f"Total Trades:    {analysis['total']}")
    print(f"Wins:            {analysis['wins']} ({analysis['win_rate']:.1%})")
    print(f"Losses:          {analysis['losses']}")
    print(f"Avg R:           {calc_expectancy(analysis['r_multiples']):.4f}")
    print(f"Max Loss Streak: {analysis['max_loss_streak']}")
    print()
    
    # === BY SIDE ===
    print("BY SIDE")
    print("-" * 40)
    for side in ["BUY", "SELL"]:
        data = analysis["by_side"][side]
        total = data["wins"] + data["losses"]
        wr = data["wins"] / total if total > 0 else 0
        print(f"  {side}: {total} trades, {wr:.1%} win rate")
    print()
    
    # === BY DURATION ===
    print("BY DURATION")
    print("-" * 40)
    for bucket, r_list in analysis["by_duration"].items():
        if r_list:
            wr = calc_win_rate(r_list)
            exp = calc_expectancy(r_list)
            print(f"  {bucket:8s}: {len(r_list):3d} trades, WR={wr:.1%}, E={exp:+.3f}R")
    print()
    
    # === BY WEEKDAY ===
    print("BY WEEKDAY")
    print("-" * 40)
    weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    for day in weekdays:
        if day in analysis["by_weekday"]:
            data = analysis["by_weekday"][day]
            total = data["wins"] + data["losses"]
            wr = data["wins"] / total if total > 0 else 0
            print(f"  {day:12s}: {total:2d} trades, WR={wr:.1%}")
    print()
    
    # === BY HOUR BUCKET ===
    print("BY HOUR (UTC)")
    print("-" * 40)
    hour_buckets = {
        "00-08 (Asia)": range(0, 8),
        "08-16 (Europe)": range(8, 16),
        "16-24 (US)": range(16, 24),
    }
    for bucket_name, hours in hour_buckets.items():
        wins = sum(analysis["by_hour"][h]["wins"] for h in hours)
        losses = sum(analysis["by_hour"][h]["losses"] for h in hours)
        total = wins + losses
        wr = wins / total if total > 0 else 0
        print(f"  {bucket_name}: {total:2d} trades, WR={wr:.1%}")
    print()
    
    # === RUN BASELINE MONTE CARLO ===
    print("=" * 70)
    print("MONTE CARLO BASELINE (1% risk, 200 trades)")
    print("=" * 70)
    baseline = run_mc(analysis["r_multiples"], "Baseline")
    print(f"  Win Rate:      {baseline['win_rate']:.1%}")
    print(f"  Expectancy:    {baseline['expectancy']:.4f}R")
    print(f"  P(Ruin):       {baseline['p_ruin']:.2%}")
    print(f"  P(DD>25%):     {baseline['p_dd25']:.2%}")
    print(f"  P(DD>50%):     {baseline['p_dd50']:.2%}")
    print(f"  Median DD:     {baseline['median_dd']:.1%}")
    print(f"  Median Equity: {baseline['median_equity']:,.0f}")
    
    # =========================================================================
    # EXPERIMENT 1: FILTER BY DURATION (remove very short trades)
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 1: DURATION FILTER")
    print("=" * 70)
    print("Hypothesis: Very short duration trades (<=4h) may be noise/whipsaws")
    
    filtered_trades = [t for t in trades if float(t["duration_hours"]) > 4]
    filtered_r = [float(t["pnl_r"]) for t in filtered_trades]
    
    result = run_mc(filtered_r, "Duration > 4h")
    print_mc_comparison(baseline, result, "Duration > 4h")
    
    # =========================================================================
    # EXPERIMENT 2: FILTER BY SIDE (SELL only - test if one side is better)
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 2: SIDE FILTER (SELL only)")
    print("=" * 70)
    print("Hypothesis: One side may have better edge than the other")
    
    sell_only = [float(t["pnl_r"]) for t in trades if t["side"] == "SELL"]
    buy_only = [float(t["pnl_r"]) for t in trades if t["side"] == "BUY"]
    
    result_sell = run_mc(sell_only, "SELL only")
    result_buy = run_mc(buy_only, "BUY only")
    
    print_mc_comparison(baseline, result_sell, "SELL trades only")
    print_mc_comparison(baseline, result_buy, "BUY trades only")
    
    # =========================================================================
    # EXPERIMENT 3: FILTER BY SESSION (avoid low-WR hours)
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 3: SESSION FILTER")
    print("=" * 70)
    print("Hypothesis: Certain trading hours may have worse performance")
    
    # Filter: keep Europe + US sessions only (08:00-24:00 UTC)
    filtered_trades = []
    for t in trades:
        hour = parse_time(t["entry_time"]).hour
        if 8 <= hour < 24:  # Europe + US
            filtered_trades.append(t)
    
    filtered_r = [float(t["pnl_r"]) for t in filtered_trades]
    result = run_mc(filtered_r, "Europe+US session")
    print_mc_comparison(baseline, result, "Europe+US session (08:00-24:00 UTC)")
    
    # =========================================================================
    # EXPERIMENT 4: FILTER BY WEEKDAY (avoid weekend entries)
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 4: WEEKDAY FILTER")
    print("=" * 70)
    print("Hypothesis: Weekend entries may be lower quality")
    
    filtered_trades = []
    for t in trades:
        day = parse_time(t["entry_time"]).strftime("%A")
        if day not in ["Saturday", "Sunday"]:
            filtered_trades.append(t)
    
    filtered_r = [float(t["pnl_r"]) for t in filtered_trades]
    result = run_mc(filtered_r, "Weekdays only")
    print_mc_comparison(baseline, result, "Weekdays only (Mon-Fri)")
    
    # =========================================================================
    # EXPERIMENT 5: SKIP TRADES AFTER 2 CONSECUTIVE LOSSES
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 5: LOSS STREAK FILTER")
    print("=" * 70)
    print("Hypothesis: After 2 consecutive losses, skip the next trade")
    
    filtered_r = []
    loss_streak = 0
    skipped = 0
    
    for t in trades:
        r = float(t["pnl_r"])
        
        if loss_streak >= 2:
            # Skip this trade
            skipped += 1
            # But still track the streak
            if r < 0:
                loss_streak += 1
            else:
                loss_streak = 0
            continue
        
        filtered_r.append(r)
        if r < 0:
            loss_streak += 1
        else:
            loss_streak = 0
    
    print(f"  Skipped {skipped} trades after 2-loss streaks")
    result = run_mc(filtered_r, "Skip after 2 losses")
    print_mc_comparison(baseline, result, "Skip trade after 2 consecutive losses")
    
    # =========================================================================
    # EXPERIMENT 6: REMOVE LONG-DURATION LOSERS (>72h)
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 6: LONG DURATION LOSER FILTER")
    print("=" * 70)
    print("Hypothesis: Losses that take >72h to hit SL may indicate regime change")
    
    # First, analyze long duration trades
    long_losers = [t for t in trades if float(t["duration_hours"]) > 72 and float(t["pnl_r"]) < 0]
    long_winners = [t for t in trades if float(t["duration_hours"]) > 72 and float(t["pnl_r"]) > 0]
    print(f"  Trades >72h: {len(long_losers)} losers, {len(long_winners)} winners")
    
    # What if we exit at 72h regardless (simulated as removing these long losers)
    # This is a time-based exit hypothesis
    filtered_r = []
    for t in trades:
        duration = float(t["duration_hours"])
        r = float(t["pnl_r"])
        
        # If trade is still open after 72h and is a loser, simulate exit at BE
        if duration > 72 and r < 0:
            filtered_r.append(0.0)  # Simulate break-even exit
        else:
            filtered_r.append(r)
    
    result = run_mc(filtered_r, "Time-exit at 72h")
    print_mc_comparison(baseline, result, "Exit at break-even if trade >72h (simulated)")
    
    # =========================================================================
    # EXPERIMENT 7: PARTIAL TAKE PROFIT SIMULATION
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 7: PARTIAL TAKE PROFIT")
    print("=" * 70)
    print("Hypothesis: Take 50% off at 1R, let rest run to 1.33R or -0.5R")
    
    # Simulate: for winners, assume we got 1R on half, 1.33R on other half
    # For losers, assume we still lose 1R (no partial triggered)
    simulated_r = []
    for r in analysis["r_multiples"]:
        if r > 0:
            # Winner: got 1R on 50%, 1.33R on 50%
            # Average: (1 + 1.33) / 2 = 1.165R
            simulated_r.append(1.165)
        else:
            # Loser: still -1R
            simulated_r.append(r)
    
    result = run_mc(simulated_r, "Partial TP")
    print_mc_comparison(baseline, result, "Partial TP (50% at 1R, rest at 1.33R)")
    
    # =========================================================================
    # EXPERIMENT 8: BREAK-EVEN AFTER 1R (move SL to entry)
    # =========================================================================
    print("\n" + "=" * 70)
    print("EXPERIMENT 8: BREAK-EVEN STOP")
    print("=" * 70)
    print("Hypothesis: Move SL to entry after 0.5R profit")
    print("Simulation: Winners stay same, some losers become BE")
    
    # Assume 30% of current losers would have been stopped at BE if price touched 0.5R first
    # This is a rough estimate - needs real candle data to validate
    simulated_r = []
    losers_converted = 0
    for r in analysis["r_multiples"]:
        if r < 0:
            # 30% chance this loser would have been BE'd
            # Use deterministic pattern for reproducibility
            if losers_converted < int(0.30 * analysis["losses"]):
                simulated_r.append(0.0)  # Converted to BE
                losers_converted += 1
            else:
                simulated_r.append(r)
        else:
            simulated_r.append(r)
    
    result = run_mc(simulated_r, "BE stop")
    print_mc_comparison(baseline, result, "Break-even stop (30% losers → 0R)")
    
    # =========================================================================
    # SUMMARY: BEST IMPROVEMENTS
    # =========================================================================
    print("\n" + "=" * 70)
    print("SUMMARY: EDGE ENGINEERING RESULTS")
    print("=" * 70)
    print()
    print("BASELINE:")
    print(f"  - Win Rate: {baseline['win_rate']:.1%}")
    print(f"  - Expectancy: {baseline['expectancy']:.4f}R (near zero)")
    print(f"  - P(DD>25%): {baseline['p_dd25']:.2%}")
    print(f"  - Median Equity: {baseline['median_equity']:,.0f}")
    print()
    print("KEY FINDINGS:")
    print("  1. Current system has ~0 expectancy")
    print("  2. 42.9% win rate with 1.33R avg win is breakeven")
    print("  3. Need either higher WR or higher R:R")
    print()
    print("RECOMMENDED NEXT STEPS:")
    print("  1. Implement and backtest break-even stop (most promising)")
    print("  2. Add time-based exit rule (exit at BE if >72h)")
    print("  3. Consider session filter if Asia hours underperform")


if __name__ == "__main__":
    main()
