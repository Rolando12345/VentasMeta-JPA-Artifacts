
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

CAMPAIGNS = {
    "original": {
        "file": ROOT / "data/original/dataset_maestro.csv",
        "runs": 720,
        "conditions": 72,
        "repetitions": 10,
        "requests": 1627878
    },
    "complementary": {
        "file": ROOT / "data/complementary/dataset_complementario.csv",
        "runs": 160,
        "conditions": 32,
        "repetitions": 5,
        "requests": 484289
    }
}

FACTORS = [
    "variante",
    "operacion",
    "dataset",
    "vus"
]

METRICS = [
    "latencia_p95_ms",
    "latencia_p99_ms",
    "throughput_req_s",
    "cpu_promedio_percent",
    "ram_promedio_mb"
]

def main():

    total_runs = 0
    total_requests = 0
    total_conditions = 0

    for name, config in CAMPAIGNS.items():

        df = pd.read_csv(config["file"])

        assert len(df) == config["runs"]
        assert df["prueba"].is_unique
        assert df["solicitudes"].sum() == config["requests"]
        assert df["errores"].sum() == 0
        assert df["exitosas"].sum() == config["requests"]
        assert df["estado"].eq("COMPLETADA").all()
        assert df["codigo_salida"].eq(0).all()
        assert not df[FACTORS + METRICS].isna().any().any()

        grouped = df.groupby(FACTORS)

        assert grouped.ngroups == config["conditions"]
        assert grouped.size().eq(
            config["repetitions"]
        ).all()

        result = grouped[METRICS].agg(
            ["mean", "std", "median", "min", "max"]
        )

        result.columns = [
            "_".join(column)
            for column in result.columns
        ]

        result = result.reset_index()

        output = (
            ROOT / "analysis/descriptive"
            / f"reproduced_{name}.csv"
        )

        result.to_csv(
            output,
            index=False,
            encoding="utf-8"
        )

        total_runs += len(df)
        total_requests += int(df["solicitudes"].sum())
        total_conditions += len(result)

        print("\nCAMPAIGN:", name.upper())
        print("RUNS:", len(df))
        print("CONDITIONS:", len(result))
        print("REQUESTS:", config["requests"])
        print("ERRORS:", int(df["errores"].sum()))
        print("OUTPUT:", output.relative_to(ROOT))

        selected = result[
            (result["dataset"] == "S3")
            & (result["vus"] == 25)
        ]

        print(
            selected[
                FACTORS + [
                    "latencia_p95_ms_mean",
                    "throughput_req_s_mean",
                    "cpu_promedio_percent_mean",
                    "ram_promedio_mb_mean"
                ]
            ].to_string(index=False)
        )

    print("\nTOTAL RUNS:", total_runs)
    print("TOTAL CONDITIONS:", total_conditions)
    print("TOTAL REQUESTS:", total_requests)
    print("STATUS: DESCRIPTIVE RECALCULATION COMPLETED")

if __name__ == "__main__":
    main()
