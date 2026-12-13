
# -*- coding: utf-8 -*-

# Precios sinteticos referenciales en soles.
# No representan cotizaciones de mercado.

FAMILIAS = {
    "Libreria": [
        ("Cuaderno", ["anillado", "cosido", "universitario"],
         ["A4 80 hojas", "A4 100 hojas", "A5 100 hojas"],
         [5.0, 7.0, 4.5]),
        ("Lapicero", ["azul", "negro", "rojo"],
         ["punta fina", "punta media"], [1.2, 1.5]),
        ("Papel bond", ["blanco", "reciclado"],
         ["A4 100 hojas", "A4 500 hojas", "A3 500 hojas"],
         [5.0, 19.0, 38.0]),
    ],
    "Abarrotes": [
        ("Arroz", ["extra", "superior", "integral"],
         ["1 kg", "2 kg", "5 kg"], [4.8, 9.3, 22.5]),
        ("Azucar", ["rubia", "blanca"],
         ["1 kg", "2 kg", "5 kg"], [4.2, 8.1, 19.5]),
        ("Aceite", ["vegetal", "girasol", "soya"],
         ["500 ml", "900 ml", "1 L"], [5.5, 9.5, 10.5]),
        ("Fideos", ["spaghetti", "codito", "tallarin"],
         ["250 g", "500 g", "1 kg"], [2.0, 3.8, 7.2]),
    ],
    "Ferreteria": [
        ("Martillo", ["acero", "fibra"],
         ["12 oz", "16 oz", "20 oz"], [15, 19, 24]),
        ("Cable electrico", ["THW", "THHN"],
         ["1.5 mm2", "2.5 mm2", "4 mm2"], [2, 3.5, 5.5]),
        ("Brocha", ["natural", "sintetica"],
         ["1 pulg", "2 pulg", "3 pulg"], [4, 6, 9]),
    ],
    "Tecnologia": [
        ("Memoria USB", ["2.0", "3.0"],
         ["32 GB", "64 GB", "128 GB"], [20, 32, 55]),
        ("Mouse", ["optico", "ergonomico"],
         ["USB", "inalambrico"], [20, 35]),
        ("Cable HDMI", ["estandar", "alta velocidad"],
         ["1 m", "2 m", "3 m"], [12, 18, 25]),
    ],
    "Limpieza": [
        ("Detergente", ["polvo", "liquido"],
         ["500 g", "1 kg", "2 kg"], [7, 13, 24]),
        ("Lejia", ["tradicional", "perfumada"],
         ["500 ml", "1 L", "2 L"], [3.5, 5.5, 9.5]),
    ],
    "Hogar": [
        ("Olla", ["aluminio", "acero"],
         ["18 cm", "22 cm", "26 cm"], [35, 55, 80]),
        ("Plato", ["ceramica", "vidrio"],
         ["pequeno", "mediano", "grande"], [8, 12, 17]),
    ],
    "Cuidado personal": [
        ("Shampoo", ["suave", "anticaspa"],
         ["250 ml", "400 ml", "750 ml"], [12, 18, 30]),
        ("Jabon", ["neutro", "avena", "glicerina"],
         ["90 g", "120 g"], [3.5, 5]),
    ],
    "Ropa": [
        ("Polo", ["algodon", "deportivo"],
         ["S", "M", "L", "XL"], [25, 30, 32, 35]),
        ("Casaca", ["impermeable", "polar"],
         ["S", "M", "L", "XL"], [75, 90, 95, 100]),
    ],
    "Accesorios": [
        ("Mochila", ["escolar", "urbana"],
         ["pequena", "mediana", "grande"], [35, 55, 75]),
        ("Billetera", ["cuero sintetico", "tela"],
         ["compacta", "clasica"], [20, 30]),
    ],
}
