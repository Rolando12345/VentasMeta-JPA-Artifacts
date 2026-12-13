
from pathlib import Path
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

KEYS = ["variante", "operacion", "dataset", "vus"]

STATS = {
    "media": "mean",
    "mediana": "median",
    "desviacion_estandar": "std",
    "minimo": "min",
    "maximo": "max"
}

RTOL = 1e-8
ATOL = 1e-6

report = {}
failures = []

def compare(name, reference, reproduced, columns):

    merged = reference.merge(
        reproduced,
        on=KEYS,
        suffixes=("_ref", "_new"),
        how="outer",
        indicator=True,
        validate="one_to_one"
    )

    assert merged["_merge"].eq("both").all(), (
        f"Condition mismatch: {name}"
    )

    checked = 0
    differences = 0
    max_error = 0.0

    for col in columns:

        a = merged[col + "_ref"].to_numpy(dtype=float)
        b = merged[col + "_new"].to_numpy(dtype=float)

        valid = np.isclose(
            a, b,
            rtol=RTOL,
            atol=ATOL,
            equal_nan=False
        )

        checked += len(a)
        differences += int((~valid).sum())

        error = np.abs(a - b)

        if len(error):
            max_error = max(
                max_error,
                float(np.max(error))
            )

        for i in np.flatnonzero(~valid):

            failures.append({
                "campaign": name,
                "condition": {
                    k: str(merged.iloc[i][k])
                    for k in KEYS
                },
                "metric": col,
                "reference": float(a[i]),
                "reproduced": float(b[i])
            })

    report[name] = {
        "conditions": len(merged),
        "values_checked": checked,
        "differences": differences,
        "maximum_absolute_error": max_error
    }

    print("\nCAMPAIGN:", name.upper())
    print("CONDITIONS:", len(merged))
    print("VALUES CHECKED:", checked)
    print("DIFFERENCES:", differences)
    print("MAXIMUM ABSOLUTE ERROR:", max_error)


# ORIGINAL CAMPAIGN

original = pd.read_csv(
    ROOT / "analysis/descriptive/integral"
    / "01_estadistica_descriptiva.csv"
)

original = original.rename(columns={
    "tratamiento": "variante",
    "escala": "dataset"
})

reproduced_original = pd.read_csv(
    ROOT / "analysis/descriptive/reproduced_original.csv"
)

metrics = [
    "latencia_p95_ms",
    "latencia_p99_ms",
    "throughput_req_s",
    "cpu_promedio_percent",
    "ram_promedio_mb"
]

original = original[
    original["metrica"].isin(metrics)
].copy()

assert set(original["metrica"]) == set(metrics), (
    "Original metric names require explicit mapping"
)

assert len(original) == 360
assert original["n"].eq(10).all()

wide = original.pivot(
    index=KEYS,
    columns="metrica",
    values=list(STATS)
)

wide.columns = [
    f"{metric}_{STATS[stat]}"
    for stat, metric in wide.columns
]

wide = wide.reset_index()

original_columns = [
    f"{metric}_{stat}"
    for metric in metrics
    for stat in STATS.values()
]

compare(
    "original",
    wide,
    reproduced_original,
    original_columns
)


# COMPLEMENTARY CAMPAIGN

complementary = pd.read_csv(
    ROOT / "analysis/inferential/complementary"
    / "descriptivos.csv"
)

reproduced_complementary = pd.read_csv(
    ROOT / "analysis/descriptive"
    / "reproduced_complementary.csv"
)

complementary_metrics = [
    "latencia_p95_ms",
    "throughput_req_s",
    "cpu_promedio_percent",
    "ram_promedio_mb"
]

complementary_columns = [
    f"{metric}_{stat}"
    for metric in complementary_metrics
    for stat in STATS.values()
]

compare(
    "complementary",
    complementary,
    reproduced_complementary,
    complementary_columns
)


# FINAL VERIFICATION

total = sum(
    r["values_checked"] for r in report.values()
)

differences = sum(
    r["differences"] for r in report.values()
)

summary = {
    "relative_tolerance": RTOL,
    "absolute_tolerance": ATOL,
    "campaigns": report,
    "total_values_checked": total,
    "total_differences": differences,
    "equivalence_verified": differences == 0,
    "discrepancies": failures
}

output = (
    ROOT / "checksums"
    / "descriptive_reproduction_verification.json"
)

output.write_text(
    json.dumps(summary, indent=4),
    encoding="utf-8"
)

print("\nTOTAL VALUES CHECKED:", total)
print("TOTAL DIFFERENCES:", differences)

if differences:
    print("STATUS: DISCREPANCIES DETECTED")
    raise SystemExit(1)

print("STATUS: DESCRIPTIVE EQUIVALENCE VERIFIED")
