# Controlador de escalas del experimento JPA.
# La limpieza y restauracion se implementaran con validaciones previas.
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATABASE_PERMITIDA = "ventasmeta_complementario"
ESCALAS_PERMITIDAS = ("S1", "S2", "S3")
RESPALDO_S1 = BASE / "backups" / "ventasmeta_S1.sql"


def verificar_configuracion():
    if not RESPALDO_S1.is_file():
        raise RuntimeError("Falta el respaldo original de S1")
    if RESPALDO_S1.stat().st_size == 0:
        raise RuntimeError("El respaldo S1 esta vacio")
    print("BASE_PERMITIDA:", DATABASE_PERMITIDA)
    print("ESCALAS:", ", ".join(ESCALAS_PERMITIDAS))
    print("RESPALDO_S1_PROTEGIDO: True")
    print("MODO: PREPARACION_SIN_CAMBIOS_SQL")


def verificar_mysql():
    import sys
    sys.path.insert(0, str(BASE / "scripts"))
    from cargar_datos_escala import conectar, DATABASE
    if DATABASE != DATABASE_PERMITIDA:
        raise RuntimeError("Base experimental no autorizada")
    conn = conectar()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DATABASE(), CURRENT_USER(), @@hostname")
        base, usuario, servidor = cursor.fetchone()
        if base != DATABASE_PERMITIDA:
            raise RuntimeError("Conexion a base no autorizada")
        if not usuario.startswith("ventasmeta_comp@"):
            raise RuntimeError("Usuario MySQL no autorizado")
        print("MYSQL_BASE_VERIFICADA:", base)
        print("MYSQL_USUARIO_VERIFICADO:", usuario)
        print("MYSQL_SERVIDOR:", servidor)
        print("SEGURIDAD_MYSQL_OK")
    finally:
        conn.close()


def limpiar_tablas(cursor):
    cursor.execute("SELECT DATABASE()")
    if cursor.fetchone()[0] != DATABASE_PERMITIDA:
        raise RuntimeError("Limpieza bloqueada: base no autorizada")

    orden = (
        "verification_token", "log_eventos", "license", "producto_vendido",
        "venta",
        "usuario_roles",
        "inventario",
        "cliente",
        "usuario",
        "rol",
        "empresa",
    )

    for tabla in orden:
        cursor.execute(f"DELETE FROM `{tabla}`")

    print("LIMPIEZA_TRANSACCIONAL_PREPARADA")
    print("TABLAS_PROCESADAS:", len(orden))
    print("PENDIENTE_CONFIRMACION_TRANSACCION")


def verificar_tablas_vacias(cursor):
    cursor.execute("SELECT DATABASE()")
    if cursor.fetchone()[0] != DATABASE_PERMITIDA:
        raise RuntimeError("Verificacion bloqueada: base no autorizada")

    from cargar_datos_escala import TABLES
    for tabla in TABLES:
        cursor.execute(f"SELECT COUNT(*) FROM `{tabla}`")
        cantidad = cursor.fetchone()[0]
        if cantidad != 0:
            raise RuntimeError(f"Limpieza incompleta: {tabla}={cantidad}")

    print("OCHO_TABLAS_VACIAS_VERIFICADAS")
    print("TRANSACCION_PENDIENTE_DE_COMMIT")


def cambiar_escala(escala, password_hash, autorizar_reemplazo=False):
    if not RESPALDO_S1.is_file() or RESPALDO_S1.stat().st_size == 0:
        raise RuntimeError("RESPALDO_S1_NO_DISPONIBLE: cambio de escala bloqueado")
    if escala not in ESCALAS_PERMITIDAS:
        raise ValueError("Escala no autorizada")
    if not autorizar_reemplazo:
        raise RuntimeError("Cambio bloqueado: falta autorizar reemplazo seguro")
    if not isinstance(password_hash, str) or not password_hash.startswith("$2"):
        raise RuntimeError("Hash experimental invalido")

    verificar_configuracion()
    import sys
    sys.path.insert(0, str(BASE / "scripts"))
    from cargar_datos_escala import conectar, preparar_datos, insertar_datos, verificar_carga

    datos = preparar_datos(escala)
    conn = conectar()
    try:
        cursor = conn.cursor()
        limpiar_tablas(cursor)
        verificar_tablas_vacias(cursor)
        insertar_datos(cursor, datos, password_hash)
        verificar_carga(cursor, escala)
        conn.commit()
        print("ESCALA_CARGADA_Y_CONFIRMADA:", escala)
    except Exception:
        conn.rollback()
        print("CAMBIO_ESCALA_REVERTIDO")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    verificar_configuracion()
    verificar_mysql()
