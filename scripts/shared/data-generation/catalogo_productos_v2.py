
# -*- coding: utf-8 -*-

import csv
import random
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from familias_comerciales_v2 import FAMILIAS

SEED = 20261112
MAX_NOMBRE = 40

BASE = Path(__file__).resolve().parents[1]
SALIDA = BASE / "datasets" / "catalogo_maestro_v2.csv"


def generar_catalogo():
    rng = random.Random(SEED)
    productos = []
    nombres = set()

    for rubro, familias in FAMILIAS.items():
        for familia, variantes, presentaciones, precios in familias:

            if len(presentaciones) != len(precios):
                raise ValueError(
                    f"Precios incompletos: {familia}"
                )

            for variante in variantes:
                # El factor se mantiene igual para todas
                # las presentaciones de esta variante.
                factor = Decimal(
                    str(rng.uniform(0.97, 1.03))
                )

                for presentacion, precio_base in zip(
                    presentaciones, precios
                ):
                    nombre = (
                        f"{familia} {variante} {presentacion}"
                    )

                    if len(nombre) > MAX_NOMBRE:
                        raise ValueError(
                            f"Nombre supera 40 caracteres: {nombre}"
                        )

                    clave = nombre.casefold()

                    if clave in nombres:
                        raise ValueError(
                            f"Producto duplicado: {nombre}"
                        )

                    nombres.add(clave)

                    precio = (
                        Decimal(str(precio_base)) * factor
                    ).quantize(
                        Decimal("0.01"),
                        rounding=ROUND_HALF_UP
                    )

                    if precio <= 0:
                        raise ValueError(
                            f"Precio invalido: {nombre}"
                        )

                    productos.append({
                        "rubro": rubro,
                        "descripcion": nombre,
                        "precio": str(precio),
                    })

    return productos


def main():
    productos = generar_catalogo()

    SALIDA.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with SALIDA.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as archivo:

        writer = csv.DictWriter(
            archivo,
            fieldnames=[
                "rubro",
                "descripcion",
                "precio"
            ]
        )

        writer.writeheader()
        writer.writerows(productos)

    print("CATALOGO_V2_GENERADO")
    print("TOTAL:", len(productos))
    print("RUBROS:", len(FAMILIAS))
    print("ARCHIVO:", SALIDA)

    for rubro in FAMILIAS:
        cantidad = sum(
            p["rubro"] == rubro
            for p in productos
        )
        print(f"{rubro}: {cantidad}")


if __name__ == "__main__":
    main()
