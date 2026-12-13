
from pathlib import Path
import ast
import os
import re
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

OUTPUT = ROOT / "analysis/inferential/reproduced"

ORIGINAL = (
    ROOT / "analysis/descriptive"
    / "analisis_estadistico_integral.py"
)

COMPLEMENTARY = (
    ROOT / "analysis/inferential/complementary"
    / "analisis.py"
)

ORIGINAL_DATA = ROOT / "data/original/dataset_maestro.csv"

COMPLEMENTARY_DATA = (
    ROOT / "data/complementary/dataset_complementario.csv"
)

PLAN = ROOT / "configuration/complementary/plan_experimental.json"


def execute(source, name, directory):

    ast.parse(source)

    directory.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temp:

        script = Path(temp) / f"{name}.py"

        script.write_text(
            source,
            encoding="utf-8"
        )

        env = os.environ.copy()
        env["MPLBACKEND"] = "Agg"

        subprocess.run(
            [sys.executable, str(script)],
            cwd=directory,
            env=env,
            check=True
        )


def original_analysis():

    source = ORIGINAL.read_text(
        encoding="utf-8-sig"
    )

    directory = OUTPUT / "original"

    configuration = (
        f"BASE = Path({str(ROOT)!r})\n"
        f"ENTRADA = Path({str(ORIGINAL_DATA)!r})\n"
        f"SALIDA = Path({str(directory)!r})\n\n"
    )

    source, count = re.subn(
        r"(?ms)^BASE\s*=.*?(?=^TRATAMIENTOS\s*=)",
        lambda m: configuration,
        source,
        count=1
    )

    assert count == 1

    print("\nREPRODUCING ORIGINAL CAMPAIGN")

    execute(
        source,
        "original",
        OUTPUT
    )


def complementary_analysis():

    source = COMPLEMENTARY.read_text(
        encoding="utf-8-sig"
    )

    directory = OUTPUT / "complementary"

    configuration = (
        f"out = Path({str(directory)!r})\n"
        f"d = pd.read_csv({str(COMPLEMENTARY_DATA)!r})\n"
        f"p = json.loads(Path({str(PLAN)!r})"
        ".read_text(encoding='utf-8-sig'))\n"
        "assert len(d) == 160\n"
        "assert d.prueba.nunique() == 160\n"
        "assert d.errores.sum() == 0\n"
        "assert d.solicitudes.sum() == 484289\n"
    )

    source, count = re.subn(
        r"(?m)^z=zipfile\.ZipFile.*$",
        lambda m: configuration.rstrip(),
        source,
        count=1
    )

    assert count == 1

    # Reproduce statistics without generating figures.

    marker = "for m,label in metrics.items():"

    assert marker in source

    source = source.split(marker, 1)[0]

    print("\nREPRODUCING COMPLEMENTARY CAMPAIGN")

    execute(
        source,
        "complementary",
        directory
    )


def main():

    for p in (
        ORIGINAL,
        COMPLEMENTARY,
        ORIGINAL_DATA,
        COMPLEMENTARY_DATA,
        PLAN
    ):
        assert p.is_file(), f"Missing file: {p}"

    original_analysis()
    complementary_analysis()

    print("\nGENERATED CSV FILES:")

    for p in sorted(OUTPUT.rglob("*.csv")):
        print(p.relative_to(ROOT))

    print("\nORIGINAL SCRIPTS: UNMODIFIED")
    print("EXPERIMENTAL RUNS: NOT REPEATED")
    print("STATUS: INFERENTIAL RECALCULATION COMPLETED")


if __name__ == "__main__":
    main()
