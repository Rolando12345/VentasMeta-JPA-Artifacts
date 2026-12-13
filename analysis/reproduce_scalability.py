
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT / "data/complementary"
    / "dataset_complementario.csv"
)

REFERENCE = (
    ROOT / "analysis/inferential/complementary"
    / "escalabilidad.csv"
)

OUTPUT = (
    ROOT / "analysis/inferential/reproduced"
    / "complementary/escalabilidad.csv"
)

KEYS = ["operacion", "vus", "variante"]

d = pd.read_csv(SOURCE)

assert len(d) == 160
assert d.prueba.is_unique

groups = d.groupby(KEYS + ["dataset"])

assert groups.ngroups == 32
assert groups.size().eq(5).all()

result = (
    groups["latencia_p95_ms"]
    .mean()
    .unstack("dataset")
    .reset_index()
)

result.columns.name = None

assert result["S1"].gt(0).all()

result["ratio_S3_S1"] = (
    result["S3"] / result["S1"]
)

result = result[
    KEYS + ["S1", "S3", "ratio_S3_S1"]
]

result = result.sort_values(
    KEYS
).reset_index(drop=True)

reference = pd.read_csv(REFERENCE)

reference = reference.sort_values(
    KEYS
).reset_index(drop=True)

assert len(result) == len(reference) == 16
assert result[KEYS].equals(reference[KEYS])

columns = ["S1", "S3", "ratio_S3_S1"]

a = reference[columns].to_numpy(dtype=float)
b = result[columns].to_numpy(dtype=float)

valid = np.isclose(
    a, b,
    rtol=1e-8,
    atol=1e-6,
    equal_nan=False
)

differences = int((~valid).sum())

print("SCALABILITY RECORDS:", len(result))
print("NUMERIC VALUES CHECKED:", valid.size)
print("DIFFERENCES:", differences)
print("MAXIMUM ABSOLUTE ERROR:", np.abs(a-b).max())

assert differences == 0

OUTPUT.parent.mkdir(
    parents=True,
    exist_ok=True
)

result.to_csv(
    OUTPUT,
    index=False,
    encoding="utf-8"
)

print("STATUS: SCALABILITY EQUIVALENCE VERIFIED")
