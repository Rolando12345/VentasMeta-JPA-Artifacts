import os
import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
RESPALDO = BASE / "backups" / "ventasmeta_S1.sql"
MYSQL = Path(__import__("os").environ.get('VENTASMETA_MYSQL_BIN', 'mysql'))
BASE_PERMITIDA = "ventasmeta_experiment"

def restaurar_s1(autorizar=False):
    if not autorizar:
        raise RuntimeError("RESTAURACION_NO_AUTORIZADA")
    if not RESPALDO.is_file() or RESPALDO.stat().st_size == 0:
        raise RuntimeError("RESPALDO_S1_NO_DISPONIBLE")
    if not MYSQL.is_file():
        raise RuntimeError("CLIENTE_MYSQL_NO_DISPONIBLE")
    from cargar_datos_escala import conectar
    conexion = conectar()
    try:
        cursor = conexion.cursor()
        cursor.execute("SELECT DATABASE()")
        if cursor.fetchone()[0] != BASE_PERMITIDA:
            raise RuntimeError("BASE_NO_AUTORIZADA")
        cursor.close()
    finally:
        conexion.close()
    password = os.environ.get("VENTASMETA_LAB_DB_PASSWORD")
    if not password:
        raise RuntimeError("PASSWORD_EXPERIMENTAL_NO_CONFIGURADO")
    entorno = os.environ.copy()
    entorno["MYSQL_PWD"] = password
    comando = [str(MYSQL), "--host=localhost", "--port=3306", "--user=ventasmeta_lab", "--default-character-set=utf8mb4", "--database=" + BASE_PERMITIDA]
    with RESPALDO.open("rb") as archivo:
        resultado = subprocess.run(comando, stdin=archivo, env=entorno, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if resultado.returncode != 0:
        raise RuntimeError("RESTAURACION_S1_FALLIDA: " + resultado.stderr.decode("utf-8", errors="replace")[-1500:])
    conexion = conectar()
    try:
        cursor = conexion.cursor()
        cursor.execute(
            "UPDATE usuario SET premium=1 "
            "WHERE id=2 "
            "AND email='usuario2.empresa1@example.com' "
            "AND enabled=1"
        )
        if cursor.rowcount != 1:
            raise RuntimeError("USUARIO_O2_PREMIUM_NO_ACTUALIZADO")
        conexion.commit()
        cursor.close()
    finally:
        conexion.close()

    print("RESTAURACION_S1_COMPLETADA")

if __name__ == "__main__":
    raise SystemExit("USAR_DESDE_ORQUESTADOR_CON_AUTORIZACION")
