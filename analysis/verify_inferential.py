
from pathlib import Path
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "analysis/inferential/reproduced"

RTOL = 1e-8
ATOL = 1e-6

CAMPAIGNS = {
    "original": (
        ROOT / "analysis/descriptive/integral",
        BASE / "original"
    ),
    "complementary": (
        ROOT / "analysis/inferential/complementary",
        BASE / "complementary"
    )
}

report = []
missing = []

for campaign, (reference, reproduced) in CAMPAIGNS.items():

    print("\nCAMPAIGN:", campaign.upper())

    for p in sorted(reference.glob("*.csv")):

        q = reproduced / p.name

        if not q.is_file():
            missing.append({
                "campaign": campaign,
                "file": p.name
            })
            print("NOT REPRODUCED:", p.name)
            continue

        a = pd.read_csv(p)
        b = pd.read_csv(q)

        entry = {
            "campaign": campaign,
            "file": p.name,
            "reference_rows": len(a),
            "reproduced_rows": len(b),
            "numeric_values": 0,
            "differences": 0,
            "status": "VERIFIED"
        }

        if (
            a.shape != b.shape
            or list(a.columns) != list(b.columns)
        ):
            entry["status"] = "STRUCTURE_MISMATCH"
            report.append(entry)
            print("STRUCTURE MISMATCH:", p.name)
            continue

        for col in a.columns:

            if (
                pd.api.types.is_numeric_dtype(a[col])
                and pd.api.types.is_numeric_dtype(b[col])
            ):

                x = a[col].to_numpy(dtype=float)
                y = b[col].to_numpy(dtype=float)

                valid = np.isclose(
                    x, y,
                    rtol=RTOL,
                    atol=ATOL,
                    equal_nan=True
                )

                entry["numeric_values"] += len(x)

            else:

                x = a[col].astype("string").fillna("")
                y = b[col].astype("string").fillna("")

                valid = x.eq(y).to_numpy(dtype=bool)

            entry["differences"] += int((~valid).sum())

        if entry["differences"]:
            entry["status"] = "DIFFERENCES"

        report.append(entry)

        print(
            entry["status"],
            "|", p.name,
            "| NUMERIC VALUES:", entry["numeric_values"],
            "| DIFFERENCES:", entry["differences"]
        )

verified = sum(
    x["status"] == "VERIFIED"
    for x in report
)

failed = len(report) - verified

total = sum(
    x["numeric_values"]
    for x in report
)

differences = sum(
    x["differences"]
    for x in report
)

required = {
    ("original", "02_comparaciones_T0.csv"),
    ("complementary", "comparaciones_pareadas.csv")
}

confirmed = {
    (x["campaign"], x["file"])
    for x in report
    if x["status"] == "VERIFIED"
}

primary_verified = required.issubset(confirmed)

summary = {
    "relative_tolerance": RTOL,
    "absolute_tolerance": ATOL,
    "files_compared": len(report),
    "files_verified": verified,
    "files_with_discrepancies": failed,
    "numeric_values_checked": total,
    "total_differences": differences,
    "primary_comparison_files_verified": primary_verified,
    "files_not_reproduced": missing,
    "details": report
}

output = (
    ROOT / "checksums"
    / "inferential_reproduction_verification.json"
)

output.write_text(
    json.dumps(summary, indent=4),
    encoding="utf-8"
)

print("\nFILES COMPARED:", len(report))
print("FILES VERIFIED:", verified)
print("FILES WITH DISCREPANCIES:", failed)
print("FILES NOT REPRODUCED:", len(missing))
print("NUMERIC VALUES CHECKED:", total)
print("TOTAL DIFFERENCES:", differences)
print("PRIMARY COMPARISONS VERIFIED:", primary_verified)

if failed == 0 and primary_verified:
    print("STATUS: INFERENTIAL EQUIVALENCE VERIFIED")
else:
    print("STATUS: REVIEW REQUIRED")
    raise SystemExit(1)
