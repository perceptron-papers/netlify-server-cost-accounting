#!/usr/bin/env python3
"""Netlify Server total-cost accounting from listed prices.

Every rate below is a listed/documented price read on Dec 16, 2026 from
Netlify's own changelog, pricing page, and credits docs, plus Railway's
pricing page for one comparison. Nothing here was measured on either
platform and no account on either platform was used. The workloads are
defined scenarios, labeled as such; change them and rerun.

Sources:
  https://www.netlify.com/changelog/2026-12-08-netlify-server-pricing/
  https://www.netlify.com/pricing/
  https://docs.netlify.com/manage/billing/billing-for-credit-based-plans/how-credits-work/
  https://railway.com/pricing

Run:  python3 netlify_server_cost.py            # all tables
      python3 netlify_server_cost.py --json     # machine-readable
"""
import argparse
import json
from dataclasses import dataclass, field

# --- Listed Netlify rates (Dec 16, 2026) -----------------------------------
SERVER_CREDITS_PER_GB_HOUR = 3        # Netlify Server, reserved memory
FUNCTIONS_CREDITS_PER_GB_HOUR = 10    # Functions/Preview/Agent/Database compute
BANDWIDTH_CREDITS_PER_GB = 20
REQUEST_CREDITS_PER_10K = 2
PRODUCTION_DEPLOY_CREDITS = 15
IDLE_TAIL_MINUTES = 5                 # instance stops after 5 idle minutes, billed

INSTANCE_GB = {"small": 1, "medium": 2, "large": 4}

# plan -> (monthly price USD, included credits, add-on pack (credits, USD) or None)
PLANS = {
    "free":     (0,  300,  None),          # hard limit: projects pause at zero
    "personal": (9,  1000, (500, 5)),
    "pro":      (20, 3000, (1500, 10)),    # Pro tiers go up to 20,000 credits
}

# --- Listed Railway service rates (Dec 16, 2026), for comparison only ------
RAILWAY_MEM_USD_PER_GB_SEC = 0.00000386
RAILWAY_CPU_USD_PER_VCPU_SEC = 0.00000772
RAILWAY_EGRESS_USD_PER_GB = 0.05
SECONDS_PER_30D_MONTH = 30 * 24 * 3600


def credit_value_usd(plan: str) -> float:
    """Marginal dollar value of one credit at the plan's add-on rate.

    Pro: $10 / 1,500 = $0.00667. Personal: $5 / 500 = $0.01.
    Free has no add-on; credits there are a hard cap, not a price.
    """
    _, _, pack = PLANS[plan]
    if pack is None:
        return float("nan")
    credits, dollars = pack
    return dollars / credits


@dataclass
class Workload:
    """One defined month of usage. All fields are scenario inputs."""
    name: str
    instance: str = "small"
    running_hours: float = 0.0        # hours an instance is up, idle tails included
    instances: int = 1                # concurrent instances while running
    requests: int = 0                 # web requests meter (includes API calls)
    bandwidth_gb: float = 0.0         # data sent out to the internet
    production_deploys: int = 0
    notes: str = ""

    def credits(self) -> dict:
        gb = INSTANCE_GB[self.instance]
        parts = {
            "server": SERVER_CREDITS_PER_GB_HOUR * gb * self.running_hours * self.instances,
            "requests": REQUEST_CREDITS_PER_10K * self.requests / 10_000,
            "bandwidth": BANDWIDTH_CREDITS_PER_GB * self.bandwidth_gb,
            "deploys": PRODUCTION_DEPLOY_CREDITS * self.production_deploys,
        }
        parts["total"] = sum(parts.values())
        return parts


def plan_bill(workload: Workload, plan: str) -> dict:
    """Total monthly bill for a workload on a plan, at listed prices.

    Add-on credits are priced at the marginal add-on rate (auto recharge
    increments), not rounded up to whole packs, so plans compare cleanly.
    """
    price, included, pack = PLANS[plan]
    # Listed eligibility: medium/large and >1 instance are Pro/Enterprise only.
    eligible = plan == "pro" or (workload.instance == "small" and workload.instances == 1)
    total = workload.credits()["total"]
    over = max(0.0, total - included)
    if pack is None:
        return {"plan": plan, "credits": total, "included": included,
                "over": over, "bill_usd": price if over == 0 else None,
                "paused": over > 0, "eligible": eligible}
    return {"plan": plan, "credits": total, "included": included,
            "over": over, "bill_usd": price + over * credit_value_usd(plan),
            "paused": False, "eligible": eligible}


def idle_tail_hours(sessions_per_day: float, work_minutes: float, days: int = 30) -> dict:
    """Billed hours for a bursty workload that cold-starts every session.

    Each session bills its work minutes plus the 5-minute idle tail before
    the instance stops. Assumes sessions are spaced more than 5 minutes
    apart; closer spacing keeps one instance up and bills the gap instead.
    """
    billed_min = sessions_per_day * days * (work_minutes + IDLE_TAIL_MINUTES)
    tail_min = sessions_per_day * days * IDLE_TAIL_MINUTES
    return {"billed_hours": billed_min / 60, "tail_hours": tail_min / 60,
            "tail_share": tail_min / billed_min if billed_min else 0.0}


def functions_breakeven_duty_cycle() -> float:
    """Execution share above which Server beats Functions per GB-hour.

    Server bills 3 credits per reserved GB-hour including idle tails.
    Functions bill 10 credits per executed GB-hour. Server is cheaper
    when 3 * running < 10 * executing, i.e. executing/running > 0.30.
    """
    return SERVER_CREDITS_PER_GB_HOUR / FUNCTIONS_CREDITS_PER_GB_HOUR


def railway_service_usd(memory_gb: float, avg_vcpu: float, egress_gb: float,
                        hours: float = 720) -> float:
    """Railway deployed-service cost at listed per-second rates.

    Memory bills for the whole running time; CPU bills on use. This is
    the structural difference from Netlify Server, whose listed meter
    names reserved memory only and lists no CPU meter.
    """
    seconds = hours * 3600
    return (memory_gb * RAILWAY_MEM_USD_PER_GB_SEC * seconds
            + avg_vcpu * RAILWAY_CPU_USD_PER_VCPU_SEC * seconds
            + egress_gb * RAILWAY_EGRESS_USD_PER_GB)


# --- Defined scenarios ------------------------------------------------------
# Running hours include idle tails. Requests/bandwidth/deploys draw from the
# same credit pool as the server; that sharing is the point of the exercise.
SCENARIOS = [
    Workload(
        name="internal tool, small, office hours",
        instance="small", running_hours=22 * 8,   # 22 weekdays, 8 h up per day
        requests=200_000, bandwidth_gb=5, production_deploys=20,
        notes="Stateful internal app used by a team during the workday."),
    Workload(
        name="always-on websocket app, small",
        instance="small", running_hours=720,      # never idle for 5 minutes
        requests=1_000_000, bandwidth_gb=50, production_deploys=10,
        notes="One instance held up around the clock by live connections."),
    Workload(
        name="bursty API, medium, 100 running hours",
        instance="medium", running_hours=100,
        requests=5_000_000, bandwidth_gb=100, production_deploys=30,
        notes="2 GB instance, up 100 h in the month including idle tails."),
    Workload(
        name="always-on, large, 3 instances",
        instance="large", running_hours=720, instances=3,
        requests=10_000_000, bandwidth_gb=500, production_deploys=40,
        notes="Pro ceiling shape: 3 x 4 GB instances, always up."),
]


def always_on_table() -> list:
    rows = []
    for size, gb in INSTANCE_GB.items():
        credits = SERVER_CREDITS_PER_GB_HOUR * gb * 720
        rows.append({
            "instance": size, "gb": gb, "credits_per_month": credits,
            "usd_at_pro_addon_rate": credits * credit_value_usd("pro"),
            "share_of_pro_pool_pct": 100 * credits / PLANS["pro"][1],
            "share_of_personal_pool_pct": 100 * credits / PLANS["personal"][1],
            "free_pool_days": PLANS["free"][1] / (SERVER_CREDITS_PER_GB_HOUR * gb * 24),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="emit JSON instead of tables")
    args = ap.parse_args()

    tail = idle_tail_hours(sessions_per_day=20, work_minutes=2)
    results = {
        "credit_value_usd": {p: credit_value_usd(p) for p in ("personal", "pro")},
        "server_usd_per_gb_hour_pro_rate":
            SERVER_CREDITS_PER_GB_HOUR * credit_value_usd("pro"),
        "always_on": always_on_table(),
        "scenarios": [
            {"name": w.name, "notes": w.notes, "credits": w.credits(),
             "bills": {p: plan_bill(w, p) for p in PLANS}}
            for w in SCENARIOS
        ],
        "idle_tail_20_sessions_2min": tail,
        "functions_breakeven_duty_cycle": functions_breakeven_duty_cycle(),
        # Avg vCPU where Railway listed service cost (1 GB, 50 GB egress,
        # always-on) crosses Netlify Server+bandwidth marginal credits.
        "railway_breakeven_avg_vcpu": (
            (2160 + 1000) * credit_value_usd("pro")
            - railway_service_usd(1, 0, egress_gb=50)
        ) / (RAILWAY_CPU_USD_PER_VCPU_SEC * 720 * 3600),
        "railway_always_on_1gb": {
            f"avg_vcpu_{v}": railway_service_usd(1, v, egress_gb=50)
            for v in (0.05, 0.1, 0.25, 0.5, 1.0)
        },
    }
    if args.json:
        print(json.dumps(results, indent=2))
        return

    print("Credit value at add-on rates: "
          f"Personal ${results['credit_value_usd']['personal']:.4f}, "
          f"Pro ${results['credit_value_usd']['pro']:.4f}")
    print(f"Netlify Server: ${results['server_usd_per_gb_hour_pro_rate']:.3f} "
          "per GB-hour at the Pro add-on rate\n")

    print("Always-on single instance, 720 h month (server meter only):")
    print(f"{'size':<8}{'credits':>9}{'$/mo':>8}{'% Pro pool':>12}"
          f"{'% Personal':>12}{'Free days':>11}")
    for r in results["always_on"]:
        print(f"{r['instance']:<8}{r['credits_per_month']:>9.0f}"
              f"{r['usd_at_pro_addon_rate']:>8.2f}"
              f"{r['share_of_pro_pool_pct']:>11.0f}%"
              f"{r['share_of_personal_pool_pct']:>11.0f}%"
              f"{r['free_pool_days']:>11.1f}")

    print("\nDefined workloads, all meters, total bill by plan:")
    for s in results["scenarios"]:
        c = s["credits"]
        print(f"\n{s['name']}")
        print(f"  credits: server {c['server']:.0f} + requests {c['requests']:.0f} "
              f"+ bandwidth {c['bandwidth']:.0f} + deploys {c['deploys']:.0f} "
              f"= {c['total']:.0f}")
        for plan, b in s["bills"].items():
            if not b["eligible"]:
                print(f"  {plan:<9} not eligible: medium/large or multi-instance "
                      "is Pro/Enterprise only at listed limits")
            elif b["paused"]:
                print(f"  {plan:<9} {b['credits']:.0f} credits vs {b['included']} "
                      "included: pool exhausted, projects pause")
            else:
                print(f"  {plan:<9} bill ${b['bill_usd']:.2f} "
                      f"({b['over']:.0f} credits over the included pool)")

    print(f"\nIdle tails: 20 sessions/day x 2 min work = "
          f"{tail['billed_hours']:.0f} billed hours/month, "
          f"{tail['tail_hours']:.0f} of them idle tail "
          f"({100 * tail['tail_share']:.0f}% of billed time)")
    print(f"Server vs Functions break-even duty cycle: "
          f"{100 * results['functions_breakeven_duty_cycle']:.0f}% executing")
    print("\nRailway listed service rates, always-on 1 GB, 50 GB egress:")
    for k, v in results["railway_always_on_1gb"].items():
        print(f"  {k}: ${v:.2f}/month")
    print(f"  break-even vs Netlify marginal server+bandwidth credits: "
          f"{results['railway_breakeven_avg_vcpu']:.2f} avg vCPU")


if __name__ == "__main__":
    main()
