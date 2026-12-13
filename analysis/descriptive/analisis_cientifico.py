
import json
import platform
from pathlib import Path
from itertools import product
from datetime import datetime
from importlib.metadata import version

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

# =====================================================
# CONFIGURATION
# =====================================================

ROOT = Path(__import__("os").environ["VENTASMETA_WORKSPACE"]) / 'VentasMeta-JPA-Experiment'

SOURCE = ROOT / "auditoria_cientifica_20261127_131356"

OUTPUT = ROOT / (
    "analisis_cientifico_"
    + datetime.now().strftime("%Y%m%d_%H%M%S")
)

TABLES = OUTPUT / "tables"
FIGURES = OUTPUT / "figures"

TABLES.mkdir(parents=True, exist_ok=True)
FIGURES.mkdir(parents=True, exist_ok=True)

SEED = 20261127
BOOTSTRAP = 10000

rng = np.random.default_rng(SEED)

TREATMENTS = ["T0", "T1", "T2", "T3"]
OPERATIONS = ["O1", "O2"]
SCALES = ["S1", "S2", "S3"]
VUS = [1, 10, 25]

KEYS = ["variante", "operacion", "dataset", "vus"]

METRICS = {
    "latencia_promedio_ms": "Mean latency (ms)",
    "latencia_mediana_ms": "Median latency (ms)",
    "latencia_p90_ms": "P90 latency (ms)",
    "latencia_p95_ms": "P95 latency (ms)",
    "latencia_p99_ms": "P99 latency (ms)",
    "throughput_req_s": "Throughput (requests/s)",
    "cpu_promedio_percent": "Mean CPU utilization (%)",
    "ram_promedio_mb": "Mean RSS memory (MB)",
    "cpu_max_percent": "Peak CPU utilization (%)",
    "ram_max_mb": "Peak RSS memory (MB)"
}

PRIMARY = "latencia_p95_ms"

CORE_METRICS = [
    "latencia_p95_ms",
    "latencia_p99_ms",
    "throughput_req_s",
    "cpu_promedio_percent",
    "ram_promedio_mb"
]

COLORS = {
    "T0": "#555555",
    "T1": "#4477AA",
    "T2": "#228833",
    "T3": "#AA3377"
}

print("=" * 70)
print("VENTASMETA - SCIENTIFIC STATISTICAL ANALYSIS")
print("=" * 70)

# =====================================================
# 1. LOAD VALIDATED DATA
# =====================================================

df = pd.read_csv(
    SOURCE / "dataset_maestro.csv",
    encoding="utf-8-sig"
)

df["vus"] = pd.to_numeric(df["vus"])
df["repeticion"] = pd.to_numeric(df["repeticion"])

for metric in METRICS:
    df[metric] = pd.to_numeric(
        df[metric], errors="raise"
    )

assert len(df) == 720
assert df["prueba"].nunique() == 720
assert df["estado"].eq("COMPLETADA").all()
assert df[list(METRICS)].notna().all().all()
assert np.isfinite(df[list(METRICS)]).all().all()

groups = df.groupby(KEYS, sort=True)

expected = set(product(
    TREATMENTS, OPERATIONS, SCALES, VUS
))

assert set(groups.groups) == expected
assert groups.size().eq(10).all()

print("[OK] 720 executions and 72 conditions")

# =====================================================
# 2. STATISTICAL FUNCTIONS
# =====================================================

def bootstrap_mean_ci(values):

    values = np.asarray(values, dtype=float)

    samples = rng.choice(
        values,
        size=(BOOTSTRAP, len(values)),
        replace=True
    )

    means = samples.mean(axis=1)

    return np.percentile(means, [2.5, 97.5])


def cliffs_delta(treatment, baseline):

    a = np.asarray(treatment)
    b = np.asarray(baseline)

    differences = a[:, None] - b[None, :]

    return (
        np.sum(differences > 0)
        - np.sum(differences < 0)
    ) / differences.size


def effect_category(delta):

    magnitude = abs(delta)

    if magnitude < 0.147:
        return "Negligible"
    if magnitude < 0.33:
        return "Small"
    if magnitude < 0.474:
        return "Medium"

    return "Large"


def improvement(treatment, baseline, metric):

    if baseline == 0:
        return np.nan

    if metric == "throughput_req_s":
        return 100 * (treatment / baseline - 1)

    return 100 * (1 - treatment / baseline)


def bootstrap_improvement(a, b, metric):

    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)

    aa = rng.choice(
        a, size=(BOOTSTRAP, len(a)), replace=True
    ).mean(axis=1)

    bb = rng.choice(
        b, size=(BOOTSTRAP, len(b)), replace=True
    ).mean(axis=1)

    valid = bb != 0

    if not valid.any():
        return np.nan, np.nan

    ratio = aa[valid] / bb[valid]

    if metric == "throughput_req_s":
        changes = 100 * (ratio - 1)
    else:
        changes = 100 * (1 - ratio)

    return np.percentile(changes, [2.5, 97.5])


# =====================================================
# 3. DESCRIPTIVE STATISTICS
# =====================================================

descriptive = []

for key, group in groups:

    treatment, operation, scale, vus = key

    for metric, label in METRICS.items():

        values = group[metric].to_numpy()
        mean = values.mean()
        sd = values.std(ddof=1)

        lower, upper = bootstrap_mean_ci(values)

        descriptive.append({
            "Treatment": treatment,
            "Operation": operation,
            "Dataset": scale,
            "VUs": vus,
            "Metric": metric,
            "Metric_label": label,
            "N": len(values),
            "Mean": mean,
            "Median": np.median(values),
            "SD": sd,
            "Minimum": values.min(),
            "Maximum": values.max(),
            "Q1": np.percentile(values, 25),
            "Q3": np.percentile(values, 75),
            "CV_percent": (
                100 * sd / mean if mean else np.nan
            ),
            "CI95_lower": lower,
            "CI95_upper": upper
        })

desc = pd.DataFrame(descriptive)

desc.to_csv(
    TABLES / "01_descriptive_statistics.csv",
    index=False
)

print("[OK] Descriptive statistics:", len(desc))

# =====================================================
# 4. COMPARISONS AGAINST BASELINE
# =====================================================

comparisons = []

for operation, scale, vus in product(
    OPERATIONS, SCALES, VUS
):

    baseline = groups.get_group(
        ("T0", operation, scale, vus)
    )

    for treatment in TREATMENTS[1:]:

        current = groups.get_group(
            (treatment, operation, scale, vus)
        )

        for metric in METRICS:

            a = current[metric].to_numpy()
            b = baseline[metric].to_numpy()

            test = stats.mannwhitneyu(
                a, b,
                alternative="two-sided",
                method="asymptotic"
            )

            delta = cliffs_delta(a, b)

            change = improvement(
                a.mean(), b.mean(), metric
            )

            lower, upper = bootstrap_improvement(
                a, b, metric
            )

            comparisons.append({
                "Treatment": treatment,
                "Baseline": "T0",
                "Operation": operation,
                "Dataset": scale,
                "VUs": vus,
                "Metric": metric,
                "Baseline_mean": b.mean(),
                "Treatment_mean": a.mean(),
                "Improvement_percent": change,
                "Improvement_CI95_lower": lower,
                "Improvement_CI95_upper": upper,
                "Mann_Whitney_U": test.statistic,
                "P_raw": test.pvalue,
                "Cliffs_delta": delta,
                "Effect_size": effect_category(delta)
            })

comp = pd.DataFrame(comparisons)

# Holm correction across all 54 primary comparisons.
# Secondary outcomes form a separate exploratory family.

comp["P_Holm"] = np.nan
comp["Significant_Holm"] = False

for mask in [
    comp["Metric"].eq(PRIMARY),
    comp["Metric"].ne(PRIMARY)
]:

    reject, adjusted, _, _ = multipletests(
        comp.loc[mask, "P_raw"],
        alpha=0.05,
        method="holm"
    )

    comp.loc[mask, "P_Holm"] = adjusted
    comp.loc[mask, "Significant_Holm"] = reject

comp.to_csv(
    TABLES / "02_baseline_comparisons.csv",
    index=False
)

print("[OK] Baseline comparisons:", len(comp))

# =====================================================
# 5. TREATMENT PERFORMANCE SUMMARY
# =====================================================

summary = (
    comp.groupby(
        ["Treatment", "Operation", "Metric"]
    )
    .agg(
        Conditions=("Improvement_percent", "size"),
        Median_improvement=(
            "Improvement_percent", "median"
        ),
        Minimum_improvement=(
            "Improvement_percent", "min"
        ),
        Maximum_improvement=(
            "Improvement_percent", "max"
        ),
        Improved_conditions=(
            "Improvement_percent",
            lambda x: int((x > 0).sum())
        ),
        Significant_conditions=(
            "Significant_Holm", "sum"
        )
    )
    .reset_index()
)

summary.to_csv(
    TABLES / "03_treatment_summary.csv",
    index=False
)

# =====================================================
# 6. SCALABILITY
# =====================================================

scalability = []

for treatment, operation, vus in product(
    TREATMENTS, OPERATIONS, VUS
):

    s1 = groups.get_group(
        (treatment, operation, "S1", vus)
    )

    s3 = groups.get_group(
        (treatment, operation, "S3", vus)
    )

    for metric in CORE_METRICS:

        first = s1[metric].mean()
        last = s3[metric].mean()

        scalability.append({
            "Treatment": treatment,
            "Operation": operation,
            "VUs": vus,
            "Metric": metric,
            "S1_mean": first,
            "S3_mean": last,
            "S3_S1_ratio": (
                last / first if first else np.nan
            ),
            "Change_percent": (
                100 * (last / first - 1)
                if first else np.nan
            )
        })

scale_df = pd.DataFrame(scalability)

scale_df.to_csv(
    TABLES / "04_scalability.csv",
    index=False
)

# =====================================================
# 7. RUN-ORDER AND TEMPORAL DIAGNOSTICS
# =====================================================

df["inicio"] = pd.to_datetime(
    df["inicio"], errors="coerce", utc=True
)

ordered = df.sort_values("inicio").copy()

ordered["Run_order"] = np.arange(
    1, len(ordered) + 1
)

diagnostics = []

for key, group in ordered.groupby(KEYS):

    group = group.sort_values("Run_order")

    for metric in CORE_METRICS:

        values = group[metric].to_numpy()

        if np.std(values) == 0:
            rho, pvalue = np.nan, np.nan
        else:
            rho, pvalue = stats.spearmanr(
                np.arange(len(values)), values
            )

        diagnostics.append({
            "Treatment": key[0],
            "Operation": key[1],
            "Dataset": key[2],
            "VUs": key[3],
            "Metric": metric,
            "Spearman_run_order": rho,
            "P_exploratory": pvalue
        })

diag = pd.DataFrame(diagnostics)

diag.to_csv(
    TABLES / "05_temporal_diagnostics.csv",
    index=False
)

ordered.to_csv(
    TABLES / "06_chronological_runs.csv",
    index=False
)

# =====================================================
# 8. PUBLICATION FIGURE STYLE
# =====================================================

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.labelsize": 10,
    "axes.titlesize": 11,
    "legend.fontsize": 9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "pdf.fonttype": 42,
    "svg.fonttype": "none",
    "savefig.dpi": 600
})


def save_figure(fig, name):

    for extension in ["png", "pdf", "svg"]:

        fig.savefig(
            FIGURES / f"{name}.{extension}",
            bbox_inches="tight",
            facecolor="white"
        )

    plt.close(fig)

    print("[FIGURE]", name)


# =====================================================
# 9. LATENCY DISTRIBUTIONS
# =====================================================

for operation in OPERATIONS:

    fig, axes = plt.subplots(
        1, 3,
        figsize=(11, 3.8),
        sharey=True
    )

    for ax, scale in zip(axes, SCALES):

        subset = df[
            df["operacion"].eq(operation)
            & df["dataset"].eq(scale)
        ]

        sns.boxplot(
            data=subset,
            x="vus",
            y=PRIMARY,
            hue="variante",
            hue_order=TREATMENTS,
            palette=COLORS,
            ax=ax,
            linewidth=0.8,
            fliersize=2
        )

        ax.set_title(scale)
        ax.set_xlabel("Virtual users")
        ax.set_ylabel("P95 latency (ms)")
        ax.grid(axis="y", alpha=0.2)

        if ax.legend_:
            ax.legend_.remove()

    handles, labels = axes[0].get_legend_handles_labels()

    fig.legend(
        handles, labels,
        loc="upper center",
        ncol=4,
        frameon=False
    )

    fig.tight_layout(rect=[0, 0, 1, 0.89])

    save_figure(
        fig, f"01_p95_distribution_{operation}"
    )

# =====================================================
# 10. PERFORMANCE AND RESOURCE CURVES
# =====================================================

for index, metric in enumerate(CORE_METRICS, start=2):

    for operation in OPERATIONS:

        fig, axes = plt.subplots(
            1, 3,
            figsize=(11, 3.8),
            sharey=True
        )

        for ax, scale in zip(axes, SCALES):

            for treatment in TREATMENTS:

                subset = desc[
                    desc["Treatment"].eq(treatment)
                    & desc["Operation"].eq(operation)
                    & desc["Dataset"].eq(scale)
                    & desc["Metric"].eq(metric)
                ].sort_values("VUs")

                x = subset["VUs"].to_numpy()
                y = subset["Mean"].to_numpy()

                low = subset["CI95_lower"].to_numpy()
                high = subset["CI95_upper"].to_numpy()

                ax.plot(
                    x, y,
                    marker="o",
                    markersize=4,
                    linewidth=1.5,
                    color=COLORS[treatment],
                    label=treatment
                )

                ax.fill_between(
                    x, low, high,
                    color=COLORS[treatment],
                    alpha=0.12
                )

            ax.set_title(scale)
            ax.set_xlabel("Virtual users")
            ax.set_xticks(VUS)
            ax.set_ylabel(METRICS[metric])
            ax.grid(alpha=0.2)

        handles, labels = axes[0].get_legend_handles_labels()

        fig.legend(
            handles, labels,
            loc="upper center",
            ncol=4,
            frameon=False
        )

        fig.tight_layout(rect=[0, 0, 1, 0.89])

        save_figure(
            fig,
            f"{index:02d}_{metric}_{operation}"
        )

# =====================================================
# 11. HEATMAPS OF RELATIVE IMPROVEMENT
# =====================================================

for metric in CORE_METRICS:

    for operation in OPERATIONS:

        subset = comp[
            comp["Metric"].eq(metric)
            & comp["Operation"].eq(operation)
        ].copy()

        subset["Condition"] = (
            subset["Dataset"]
            + " / "
            + subset["VUs"].astype(str)
            + " VUs"
        )

        matrix = subset.pivot(
            index="Treatment",
            columns="Condition",
            values="Improvement_percent"
        )

        columns = [
            f"{scale} / {vus} VUs"
            for scale, vus in product(SCALES, VUS)
        ]

        matrix = matrix.reindex(
            index=TREATMENTS[1:],
            columns=columns
        )

        fig, ax = plt.subplots(figsize=(11, 3.3))

        sns.heatmap(
            matrix,
            annot=True,
            fmt=".1f",
            cmap="RdBu",
            center=0,
            linewidths=0.5,
            cbar_kws={
                "label": "Improvement vs. T0 (%)"
            },
            ax=ax
        )

        ax.set_xlabel("Experimental condition")
        ax.set_ylabel("Treatment")

        plt.setp(
            ax.get_xticklabels(),
            rotation=35,
            ha="right"
        )

        save_figure(
            fig,
            f"07_heatmap_{metric}_{operation}"
        )

# =====================================================
# 12. LATENCY-THROUGHPUT TRADE-OFF
# =====================================================

for operation in OPERATIONS:

    fig, axes = plt.subplots(
        1, 3,
        figsize=(11, 3.8),
        sharey=True
    )

    for ax, scale in zip(axes, SCALES):

        for treatment in TREATMENTS:

            subset = df[
                df["operacion"].eq(operation)
                & df["dataset"].eq(scale)
                & df["variante"].eq(treatment)
            ]

            points = subset.groupby("vus")[
                [PRIMARY, "throughput_req_s"]
            ].mean().sort_index()

            ax.plot(
                points["throughput_req_s"],
                points[PRIMARY],
                marker="o",
                color=COLORS[treatment],
                label=treatment
            )

        ax.set_title(scale)
        ax.set_xlabel("Throughput (requests/s)")
        ax.set_ylabel("P95 latency (ms)")
        ax.grid(alpha=0.2)

    handles, labels = axes[0].get_legend_handles_labels()

    fig.legend(
        handles, labels,
        loc="upper center",
        ncol=4,
        frameon=False
    )

    fig.tight_layout(rect=[0, 0, 1, 0.89])

    save_figure(
        fig, f"08_latency_throughput_{operation}"
    )

# =====================================================
# 13. EXCEL WORKBOOK
# =====================================================

with pd.ExcelWriter(
    TABLES / "scientific_results.xlsx",
    engine="openpyxl"
) as writer:

    desc.to_excel(
        writer, sheet_name="Descriptive", index=False
    )

    comp.to_excel(
        writer, sheet_name="Comparisons", index=False
    )

    summary.to_excel(
        writer, sheet_name="Treatment summary", index=False
    )

    scale_df.to_excel(
        writer, sheet_name="Scalability", index=False
    )

    diag.to_excel(
        writer, sheet_name="Temporal diagnostics", index=False
    )

    for sheet in writer.book.worksheets:

        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

# =====================================================
# 14. REPRODUCIBILITY METADATA
# =====================================================

metadata = {
    "python": platform.python_version(),
    "platform": platform.platform(),
    "seed": SEED,
    "bootstrap_resamples": BOOTSTRAP,
    "confidence_level": 0.95,
    "experimental_unit": "Individual execution",
    "executions": len(df),
    "conditions": len(groups),
    "primary_metric": PRIMARY,
    "primary_comparisons": int(
        comp["Metric"].eq(PRIMARY).sum()
    ),
    "secondary_comparisons": int(
        comp["Metric"].ne(PRIMARY).sum()
    ),
    "packages": {
        package: version(package)
        for package in [
            "numpy", "pandas", "scipy",
            "statsmodels", "matplotlib",
            "seaborn", "openpyxl"
        ]
    },
    "limitations": [
        "Inference is exploratory.",
        "Bootstrap intervals are pointwise and unadjusted.",
        "Sequential runs may not be independent.",
        "Treatment and execution order may be confounded.",
        "Run-order diagnostics do not remove confounding.",
        "No causal interaction model is fitted.",
        "Restart sensitivity requires verified segment labels.",
        "Raw HTTP percentiles are not recomputed."
    ]
}

(OUTPUT / "analysis_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8"
)

# =====================================================
# 15. FINAL CONSOLE REPORT
# =====================================================

primary = summary[
    summary["Metric"].eq(PRIMARY)
]

print("\n" + "=" * 70)
print("PRIMARY RESULTS: P95 LATENCY")
print("=" * 70)

print(
    primary[
        [
            "Treatment",
            "Operation",
            "Median_improvement",
            "Improved_conditions",
            "Significant_conditions"
        ]
    ].round(3).to_string(index=False)
)

print("\nSECONDARY RESULTS: THROUGHPUT")

print(
    summary[
        summary["Metric"].eq("throughput_req_s")
    ][
        [
            "Treatment",
            "Operation",
            "Median_improvement",
            "Improved_conditions"
        ]
    ].round(3).to_string(index=False)
)

print("\n" + "=" * 70)
print("ANALYSIS COMPLETED")
print("=" * 70)

print("Executions:", len(df))
print("Conditions:", len(groups))
print("Descriptive records:", len(desc))
print("Statistical comparisons:", len(comp))
print("PNG figures:", len(list(FIGURES.glob("*.png"))))
print("PDF figures:", len(list(FIGURES.glob("*.pdf"))))
print("SVG figures:", len(list(FIGURES.glob("*.svg"))))

print("\nOUTPUT DIRECTORY:")
print(OUTPUT)

print("\nFIN")
