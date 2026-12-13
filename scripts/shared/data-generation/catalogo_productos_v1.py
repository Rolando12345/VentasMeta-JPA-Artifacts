
import csv
import random
from decimal import Decimal
from itertools import product
from pathlib import Path

SEED = 20261112
MAX_DESCRIPCION = 40

BASE = Path(__file__).resolve().parents[1]
SALIDA = BASE / "datasets" / "catalogo_maestro.csv"

# Los precios son sintéticos, no cotizaciones reales.
# Formato: (familia, precio_base, variantes, presentaciones)
CATALOGO = {
    "Libreria": [
        ("Cuaderno", 5.50,
         ["A4", "A5", "universitario"],
         ["80 hojas", "100 hojas", "200 hojas"]),
        ("Lapicero", 1.20,
         ["azul", "negro", "rojo"],
         ["punta fina", "punta media"]),
        ("Papel bond", 18.00,
         ["A4", "oficio", "A3"],
         ["75 g", "80 g"]),
        ("Archivador", 6.50,
         ["A4", "oficio"],
         ["palanca", "lomo ancho"]),
        ("Resaltador", 2.50,
         ["amarillo", "verde", "rosado"],
         ["punta biselada"]),
    ],
    "Abarrotes": [
        ("Arroz extra", 4.80,
         ["blanco", "superior", "seleccionado"],
         ["1 kg", "2 kg", "5 kg"]),
        ("Azucar", 4.20,
         ["rubia", "blanca"],
         ["1 kg", "2 kg", "5 kg"]),
        ("Aceite vegetal", 9.50,
         ["girasol", "soya", "mezcla"],
         ["500 ml", "900 ml", "1 L"]),
        ("Fideos", 3.20,
         ["spaghetti", "tallarin", "codito"],
         ["250 g", "500 g", "1 kg"]),
        ("Avena", 4.50,
         ["tradicional", "instantanea"],
         ["200 g", "400 g", "1 kg"]),
    ],
    "Ferreteria": [
        ("Martillo", 18.00,
         ["acero", "fibra"],
         ["12 oz", "16 oz", "20 oz"]),
        ("Cable electrico", 2.80,
         ["THW", "THHN"],
         ["1.5 mm2", "2.5 mm2", "4 mm2"]),
        ("Brocha", 5.00,
         ["cerda natural", "sintetica"],
         ["1 pulg", "2 pulg", "3 pulg"]),
        ("Cinta aislante", 3.00,
         ["negra", "azul", "roja"],
         ["10 m", "20 m"]),
        ("Tornillo", 0.50,
         ["galvanizado", "inoxidable"],
         ["1 pulg", "2 pulg", "3 pulg"]),
    ],
    "Tecnologia": [
        ("Memoria USB", 22.00,
         ["USB 2.0", "USB 3.0"],
         ["32 GB", "64 GB", "128 GB"]),
        ("Mouse", 25.00,
         ["optico", "ergonomico"],
         ["USB", "inalambrico"]),
        ("Teclado", 45.00,
         ["membrana", "mecanico"],
         ["USB", "inalambrico"]),
        ("Cable HDMI", 12.00,
         ["estandar", "alta velocidad"],
         ["1 m", "2 m", "3 m"]),
        ("Audifonos", 35.00,
         ["diadema", "intraurales"],
         ["con cable", "Bluetooth"]),
    ],
    "Limpieza": [
        ("Detergente", 8.00,
         ["polvo", "liquido"],
         ["500 g", "1 kg", "2 kg"]),
        ("Lejia", 4.50,
         ["tradicional", "perfumada"],
         ["500 ml", "1 L", "2 L"]),
        ("Jabon liquido", 7.00,
         ["lavanda", "citrico", "neutro"],
         ["250 ml", "500 ml", "1 L"]),
        ("Desinfectante", 9.00,
         ["pino", "lavanda", "limon"],
         ["500 ml", "1 L", "2 L"]),
        ("Esponja", 2.00,
         ["suave", "abrasiva"],
         ["unidad", "pack 3"]),
    ],
}

def generar_catalogo():
    rng = random.Random(SEED)
    registros = []
    nombres = set()

    for rubro, familias in CATALOGO.items():
        for familia, precio_base, variantes, presentaciones in familias:
            for variante, presentacion in product(
                variantes, presentaciones
            ):
                nombre = f"{familia} {variante} {presentacion}"

                if len(nombre) > MAX_DESCRIPCION:
                    raise ValueError(
                        f"Nombre demasiado largo: {nombre}"
                    )

                if nombre in nombres:
                    raise ValueError(
                        f"Producto duplicado: {nombre}"
                    )

                nombres.add(nombre)

                factor = Decimal(
                    str(rng.uniform(0.85, 1.25))
                )
                precio = (
                    Decimal(str(precio_base)) * factor
                ).quantize(Decimal("0.01"))

                registros.append({
                    "rubro": rubro,
                    "descripcion": nombre,
                    "precio": str(precio),
                })

    return registros


def main():
    registros = generar_catalogo()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)

    with SALIDA.open(
        "w", newline="", encoding="utf-8-sig"
    ) as archivo:
        writer = csv.DictWriter(
            archivo,
            fieldnames=["rubro", "descripcion", "precio"]
        )
        writer.writeheader()
        writer.writerows(registros)

    print("CATALOGO_GENERADO_CORRECTAMENTE")
    print("Productos:", len(registros))
    print("Archivo:", SALIDA)

    for rubro in CATALOGO:
        cantidad = sum(
            1 for item in registros
            if item["rubro"] == rubro
        )
        print(f"{rubro}: {cantidad}")


if __name__ == "__main__":
    main()
