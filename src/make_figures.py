"""Make the write-up figures and the table of findings from the saved 2026 final test.

It only reads saved results. It does not fit a model or run the final test again.
Run from the repo root: python src/make_figures.py
"""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROCESSED = Path("data/processed")
FIGURES = Path("figures")
RESAMPLES = 1000

BLUE = "#257de0"
ORANGE = "#f47230"
DARK = "#191919"
GREY = "#666666"
LIGHT = "#e4e4e4"

BLOCK_STARTS = [0, 5, 10, 15, 19]
BLOCK_NAMES = ["00-04", "05-09", "10-14", "15-18", "19-23"]

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.size": 11,
    "text.color": DARK,
    "axes.labelcolor": GREY,
    "axes.edgecolor": LIGHT,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.color": GREY,
    "ytick.color": GREY,
    "axes.titlelocation": "left",
})


def share_range(trips, column="within"):
    """95% range of the share of trips where the column is true, found by redrawing whole days."""
    by_day = trips.groupby("day")[column].agg(["sum", "count"])
    rng = np.random.default_rng(1)
    picked = rng.integers(0, len(by_day), (RESAMPLES, len(by_day)))
    shares = by_day["sum"].to_numpy()[picked].sum(axis=1) / by_day["count"].to_numpy()[picked].sum(axis=1)
    return np.quantile(100 * shares, [0.025, 0.975])


def describe(trips):
    low, high = share_range(trips)
    return {
        "trips": len(trips),
        "days": trips["day"].nunique(),
        "typical_minutes": trips["typical"].mean(),
        "safe_minutes": trips["safe"].mean(),
        "buffer_minutes": (trips["safe"] - trips["typical"]).mean(),
        "real_median_minutes": trips["duration_minutes"].median(),
        "within_safe_pct": 100 * trips["within"].mean(),
        "within_low": low,
        "within_high": high,
    }


# 1. The saved predictions of the chosen model, March to September 2026
columns = ["month", "day", "hour", "day_type", "zone", "borough", "duration_minutes", "cat_1_typical", "cat_1_safe"]
trips = pd.read_parquet(PROCESSED / "final_test_2026_predictions.parquet", columns=columns)
trips = trips.rename(columns={"cat_1_typical": "typical", "cat_1_safe": "safe"})
trips = trips[trips["month"] >= 3]
trips["within"] = trips["duration_minutes"] <= trips["safe"]
trips["block"] = pd.cut(trips["hour"], BLOCK_STARTS + [24], right=False, labels=BLOCK_NAMES)

# 2. The table of findings
rows = [{"area": "All", "day_type": "all", "block": "all", **describe(trips)}]
for area in ["Manhattan", "Queens", "Brooklyn"]:
    in_area = trips[trips["borough"] == area]
    rows.append({"area": area, "day_type": "all", "block": "all", **describe(in_area)})
    for (day_type, block), group in in_area.groupby(["day_type", "block"], observed=True):
        rows.append({"area": area, "day_type": day_type, "block": block, **describe(group)})
for (day_type, block), group in trips.groupby(["day_type", "block"], observed=True):
    rows.append({"area": "All", "day_type": day_type, "block": block, **describe(group)})
findings = pd.DataFrame(rows)
findings.to_csv(PROCESSED / "findings_2026.csv", index=False)
print(findings.round(1).to_string(index=False))

over = (trips["duration_minutes"] - trips["safe"])[~trips["within"]]
print(f"\nTrips longer than the safe time: {len(over):,}; half of them by {over.median():.1f} minutes or less")

times_square = trips[(trips["zone"] == 230) & (trips["hour"] == 16) & (trips["day_type"] == "weekday")]
example = describe(times_square)
print("Times Sq, weekday, 16:00:", {name: round(float(value), 1) for name, value in example.items()})

print("\nManhattan: share of real trips covered by a round allowance")
for day_type, block, minutes in [("weekday", "15-18", 90), ("weekend", "15-18", 70), ("weekday", "00-04", 45)]:
    group = trips[(trips["borough"] == "Manhattan") & (trips["day_type"] == day_type) & (trips["block"] == block)]
    group = group.assign(covered=group["duration_minutes"] <= minutes)
    low, high = share_range(group, "covered")
    print(f"{day_type} {block}, {minutes} minutes: {100 * group['covered'].mean():.1f}% ({low:.1f} to {high:.1f}), "
          f"{len(group):,} trips")

FIGURES.mkdir(exist_ok=True)

# 3. Figure: typical and safe time by pickup hour, Manhattan
manhattan = trips[trips["borough"] == "Manhattan"]
by_hour = manhattan.groupby(["day_type", "hour"]).agg(
    trips=("typical", "size"), typical=("typical", "mean"), safe=("safe", "mean")
)
print("\nManhattan, fewest trips in one hour:", by_hour["trips"].min())

figure, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
for axis, day_type in zip(axes, ["weekday", "weekend"]):
    hours = by_hour.loc[day_type]
    axis.fill_between(hours.index, hours["typical"], hours["safe"], color=LIGHT, alpha=0.6, linewidth=0)
    axis.plot(hours.index, hours["safe"], color=ORANGE, linewidth=2, label="Safe time (aims to cover 9 trips in 10)")
    axis.plot(hours.index, hours["typical"], color=BLUE, linewidth=2, label="Typical time")
    slowest = hours["safe"].idxmax()
    for name in ["safe", "typical"]:
        value = hours.loc[slowest, name]
        axis.plot(slowest, value, "o", color=ORANGE if name == "safe" else BLUE, markersize=8,
                  markeredgecolor="white", markeredgewidth=2)
        axis.annotate(f"{value:.0f} min", (slowest, value), xytext=(0, 9 if name == "safe" else -32),
                      textcoords="offset points", ha="center")
    axis.set_title(f"{day_type.capitalize()}s", fontsize=11, color=GREY)
    axis.set_xticks([0, 4, 8, 12, 16, 20], ["0:00", "4:00", "8:00", "12:00", "16:00", "20:00"])
    axis.set_xlabel("Pickup hour")
    axis.set_ylim(0, 110)
    axis.grid(axis="y", color=LIGHT, linewidth=0.8)
    axis.set_axisbelow(True)
axes[0].set_ylabel("Minutes in the taxi")
handles, labels = axes[0].get_legend_handles_labels()
figure.suptitle("From Manhattan, a weekday afternoon taxi to JFK needs the most time",
                x=0.01, ha="left", fontsize=14, fontweight="bold")
figure.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.0, 0.93), ncol=2, frameon=False)
figure.text(0.01, 0.01,
            f"Average model answer over {len(manhattan):,} trips, March to September 2026. Holidays left out.",
            fontsize=9, color=GREY)
figure.tight_layout(rect=(0, 0.04, 1, 0.89))
figure.savefig(FIGURES / "typical-and-safe-time-by-hour.png", dpi=160, facecolor="white")

# 4. Figure: share within the safe time, month by month
scores = pd.read_parquet(PROCESSED / "final_test_2026_scores.parquet")
monthly = scores[(scores["model"] == "cat_1") & (scores["score"] == "within_safe_pct")]
monthly = monthly[monthly["scope"].str.startswith("month")].sort_values("scope")
print("\n" + monthly[["scope", "trips", "days", "value", "low", "high"]].round(1).to_string(index=False))

names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep"]
places = np.arange(len(monthly))
figure, axis = plt.subplots(figsize=(10, 4.4))
axis.axhline(90, color=GREY, linewidth=1.2, linestyle="--")
axis.annotate("Target: 90%", (4, 90), xytext=(0, 5), textcoords="offset points", ha="center", color=GREY)
axis.errorbar(places, monthly["value"], yerr=[monthly["value"] - monthly["low"], monthly["high"] - monthly["value"]],
              fmt="o", color=BLUE, markersize=9, elinewidth=2)
for place, value in zip(places, monthly["value"]):
    axis.annotate(f"{value:.0f}%", (place, value), xytext=(9, -4), textcoords="offset points",
                  bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})
axis.set_xticks(places, names)
axis.set_xlim(-0.5, 8.5)
axis.set_ylim(70, 100)
axis.set_yticks([70, 80, 90, 100], ["70%", "80%", "90%", "100%"])
axis.set_ylabel("Trips within the safe time")
axis.grid(axis="y", color=LIGHT, linewidth=0.8)
axis.set_axisbelow(True)
figure.suptitle("The safe time held up in most months of 2026, but fell short from April to June",
                x=0.01, ha="left", fontsize=14, fontweight="bold")
figure.text(0.01, 0.01, f"{monthly['trips'].sum():,} trips. Lines show the 95% range from redrawing whole days. "
            "The scale starts at 70%.", fontsize=9, color=GREY)
figure.tight_layout(rect=(0, 0.04, 1, 0.98))
figure.savefig(FIGURES / "share-within-safe-time-by-month.png", dpi=160, facecolor="white")

# 5. Figure: model against the simple table, by borough
gaps = pd.read_parquet(PROCESSED / "final_test_2026_gaps.parquet")
gaps = gaps[(gaps["comparison"] == "cat_1 minus table") & (gaps["score"] == "typical_error")]
gaps = gaps.set_index("scope").loc[["headline, Brooklyn", "headline, Queens", "headline, Manhattan"]]
print("\n" + gaps[["trips", "gap", "low", "high"]].round(2).to_string())

places = np.arange(len(gaps))[::-1]
figure, axis = plt.subplots(figsize=(10, 3.2))
axis.axvline(0, color=GREY, linewidth=1.2)
axis.errorbar(gaps["gap"], places, xerr=[gaps["gap"] - gaps["low"], gaps["high"] - gaps["gap"]],
              fmt="o", color=BLUE, markersize=9, elinewidth=2)
for place, value in zip(places, gaps["gap"]):
    axis.annotate(f"{value:.2f} min".replace("-", "\N{MINUS SIGN}"), (value, place), xytext=(4, 11),
                  textcoords="offset points", ha="right" if value > -0.1 else "center")
axis.set_yticks(places, [f"{scope.split(', ')[1]}\n{count:,} trips" for scope, count in gaps["trips"].items()])
axis.set_ylim(-0.5, 2.6)
axis.set_xlim(-1.3, 0.2)
axis.set_xlabel("Change in average error against the simple table, minutes (left of 0 = the model is better)")
axis.grid(axis="x", color=LIGHT, linewidth=0.8)
axis.set_axisbelow(True)
figure.suptitle("The model helps most outside Manhattan", x=0.01, ha="left", fontsize=14, fontweight="bold")
figure.text(0.01, 0.01, "March to September 2026. Lines show the 95% range from redrawing whole days.",
            fontsize=9, color=GREY)
figure.tight_layout(rect=(0, 0.05, 1, 0.98))
figure.savefig(FIGURES / "model-against-table-by-borough.png", dpi=160, facecolor="white")

print("\nsaved 3 figures in figures/ and data/processed/findings_2026.csv")
