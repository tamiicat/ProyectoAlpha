"""Capa Modelo (MVC): Modelos ORM y servicios alineados al Modelo Relacional de Proyecto Alpha."""

import json
import os
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from django.db import connection, models, transaction


class Obra(models.Model):
    """Mapea la tabla 'obra' según el Modelo Relacional."""

    id_obra = models.AutoField(primary_key=True)
    id_usuario = models.IntegerField()
    id_cliente = models.IntegerField()
    nombre = models.CharField(max_length=150)
    tipo = models.CharField(max_length=20, default="instalación")
    estado = models.CharField(max_length=20, default="pendiente")
    fecha_inicio = models.DateField(blank=True, null=True)
    fecha_termino = models.DateField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    class Meta:
        app_label = "models"
        db_table = "obra"
        managed = False

    def __str__(self) -> str:
        return f"{self.nombre} ({self.estado})"


class Articulo(models.Model):
    """Mapea la tabla 'articulo' según el Modelo Relacional."""

    id_articulo = models.AutoField(primary_key=True)
    id_categoria = models.IntegerField()
    id_ubicacion = models.IntegerField()
    codigo_de_barras = models.CharField(max_length=20, blank=True, null=True)
    nombre = models.CharField(max_length=200)
    stock_actual = models.IntegerField(default=0)
    stock_critico = models.IntegerField(default=0)
    unidad_de_medida = models.CharField(max_length=25, default="unidad")
    precio = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fecha_ingreso = models.DateTimeField(blank=True, null=True)
    estado = models.CharField(max_length=20, default="en bodega")
    activo = models.BooleanField(default=True)

    class Meta:
        app_label = "models"
        db_table = "articulo"
        managed = False

    def __str__(self) -> str:
        return f"{self.codigo_de_barras or self.id_articulo} - {self.nombre} ({self.stock_actual})"


_MEM_TELEMETRIA_MONGO: List[Dict[str, Any]] = []
_MEM_MERMAS_RESPALDO: List[Dict[str, Any]] = []
_SYNC_UUIDS_PROCESADOS: set = set()


def _normalizar_tipo_cardex(tipo: str) -> str:
    """Convierte alias de API/frontend a los valores ENUM de 'cardex' en el diagrama."""
    mapa = {
        "INGRESO": "ingreso",
        "EGRESO": "salida",
        "SALIDA": "salida",
        "MERMA": "merma",
        "AJUSTE": "ajuste",
        "MODIFICACION": "modificacion",
        "ELIMINACION": "eliminacion",
    }
    return mapa.get(tipo.strip().upper(), tipo.strip().lower())


def _resolver_ids_base(
    categoria_ref: Optional[Any] = None,
    ubicacion_ref: Optional[Any] = None,
) -> tuple[int, int]:
    """Resuelve id_categoria e id_ubicacion válidos desde la BD según ID, nombre o primer registro."""
    cat_id: Optional[int] = None
    ubi_id: Optional[int] = None

    try:
        with connection.cursor() as cursor:
            if categoria_ref is not None and str(categoria_ref).strip() != "":
                cat_str = str(categoria_ref).strip()
                if cat_str.isdigit():
                    cursor.execute(
                        "SELECT id_categoria FROM categoria WHERE id_categoria = %s LIMIT 1;",
                        [int(cat_str)],
                    )
                    r = cursor.fetchone()
                    if r and r[0] is not None:
                        cat_id = int(r[0])
                if cat_id is None:
                    cursor.execute(
                        "SELECT id_categoria FROM categoria WHERE LOWER(nombre) = LOWER(%s) LIMIT 1;",
                        [cat_str],
                    )
                    r = cursor.fetchone()
                    if r and r[0] is not None:
                        cat_id = int(r[0])

            if cat_id is None:
                cursor.execute(
                    "SELECT id_categoria FROM categoria ORDER BY activo DESC, id_categoria ASC LIMIT 1;"
                )
                r = cursor.fetchone()
                if r and r[0] is not None:
                    cat_id = int(r[0])

            if ubicacion_ref is not None and str(ubicacion_ref).strip() != "":
                ubi_str = str(ubicacion_ref).strip()
                if ubi_str.isdigit():
                    cursor.execute(
                        "SELECT id_ubicacion FROM ubicacion WHERE id_ubicacion = %s LIMIT 1;",
                        [int(ubi_str)],
                    )
                    r = cursor.fetchone()
                    if r and r[0] is not None:
                        ubi_id = int(r[0])
                if ubi_id is None:
                    cursor.execute(
                        """
                        SELECT id_ubicacion FROM ubicacion
                        WHERE LOWER(bodega) = LOWER(%s)
                           OR LOWER(detalle) = LOWER(%s)
                           OR LOWER(CONCAT(bodega, ' - ', COALESCE(detalle, ''))) = LOWER(%s)
                        LIMIT 1;
                        """,
                        [ubi_str, ubi_str, ubi_str],
                    )
                    r = cursor.fetchone()
                    if r and r[0] is not None:
                        ubi_id = int(r[0])

            if ubi_id is None:
                cursor.execute(
                    "SELECT id_ubicacion FROM ubicacion ORDER BY activo DESC, id_ubicacion ASC LIMIT 1;"
                )
                r = cursor.fetchone()
                if r and r[0] is not None:
                    ubi_id = int(r[0])
    except Exception:
        pass

    return cat_id or 1, ubi_id or 1


def _resolver_ids_obra() -> tuple[int, int]:
    """Obtiene un id_usuario y un id_cliente válidos desde la BD (o 1 por defecto)."""
    usr_id = 1
    cli_id = 1
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id_usuario FROM usuario ORDER BY activo DESC, id_usuario ASC LIMIT 1;"
            )
            row_usr = cursor.fetchone()
            if row_usr and row_usr[0] is not None:
                usr_id = int(row_usr[0])

            cursor.execute(
                "SELECT id_cliente FROM cliente ORDER BY activo DESC, id_cliente ASC LIMIT 1;"
            )
            row_cli = cursor.fetchone()
            if row_cli and row_cli[0] is not None:
                cli_id = int(row_cli[0])
    except Exception:
        pass
    return usr_id, cli_id


def _resolver_id_usuario(usuario_ref: Optional[str] = None) -> int:
    """Resuelve id_usuario desde correo/usuario/id o toma el primer usuario activo."""
    usr_id, _ = _resolver_ids_obra()
    if not usuario_ref:
        return usr_id
    ref_str = str(usuario_ref).strip()
    try:
        with connection.cursor() as cursor:
            if ref_str.isdigit():
                cursor.execute(
                    "SELECT id_usuario FROM usuario WHERE id_usuario = %s LIMIT 1;",
                    [int(ref_str)],
                )
                row = cursor.fetchone()
                if row and row[0] is not None:
                    return int(row[0])

            cursor.execute(
                """
                SELECT id_usuario FROM usuario
                WHERE LOWER(usuario) = LOWER(%s) OR LOWER(correo_electronico) = LOWER(%s)
                LIMIT 1;
                """,
                [ref_str, ref_str],
            )
            row = cursor.fetchone()
            if row and row[0] is not None:
                return int(row[0])
    except Exception:
        pass
    return usr_id


def _set_pg_usuario_sesion(cursor: Any, id_usuario: int) -> None:
    """Establece app.id_usuario en la sesión PostgreSQL para triggers como fn_articulo_alta_cardex()."""
    cursor.execute(
        "SELECT set_config('app.id_usuario', %s, true);",
        [str(int(id_usuario))],
    )


def _registrar_merma_sql(
    id_articulo: Optional[int],
    articulo_nombre: str,
    cantidad: int,
    motivo: str = "Defecto de fábrica",
    justificacion: str = "",
    fecha_str: Optional[str] = None,
    usuario_ref: Optional[str] = None,
    descontar_stock: bool = True,
) -> Dict[str, Any]:
    """Inserta merma en 'merma', descuenta stock si aplica y mantiene respaldo."""
    id_usuario = _resolver_id_usuario(usuario_ref)
    fecha_dt = datetime.now(timezone.utc)
    if fecha_str:
        try:
            fecha_dt = datetime.fromisoformat(str(fecha_str).replace("Z", "+00:00"))
        except Exception:
            pass

    articulo_obj = None
    if id_articulo is not None:
        articulo_obj = Articulo.objects.filter(id_articulo=int(id_articulo)).first()
    if not articulo_obj and articulo_nombre:
        articulo_obj = Articulo.objects.filter(
            nombre__iexact=articulo_nombre.strip()
        ).first()
    if not articulo_obj and articulo_nombre:
        articulo_obj = Articulo.objects.filter(
            codigo_de_barras=articulo_nombre.strip()
        ).first()

    id_art_bd = articulo_obj.id_articulo if articulo_obj else id_articulo
    nombre_art_final = (
        articulo_obj.nombre
        if articulo_obj
        else (articulo_nombre or f"Artículo #{id_articulo or 0}")
    )

    responsable_nombre = "Administrador"
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COALESCE(
                    NULLIF(TRIM(CONCAT(COALESCE(nombres, ''), ' ', COALESCE(apellidos, ''))), ''),
                    usuario,
                    'Administrador'
                )
                FROM usuario
                WHERE id_usuario = %s
                LIMIT 1;
                """,
                [id_usuario],
            )
            r_usr = cursor.fetchone()
            if r_usr and r_usr[0]:
                responsable_nombre = str(r_usr[0])
    except Exception:
        pass

    id_merma_bd: Optional[int] = None
    if id_art_bd is not None:
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    _set_pg_usuario_sesion(cursor, id_usuario)
                    cursor.execute(
                        """
                        INSERT INTO merma (
                            id_articulo, id_usuario, fecha, cantidad, motivo, justificacion
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING id_merma;
                        """,
                        [
                            int(id_art_bd),
                            int(id_usuario),
                            fecha_dt,
                            int(cantidad),
                            (motivo or "Otro")[:100],
                            (justificacion or "")[:500],
                        ],
                    )
                    row_m = cursor.fetchone()
                    if row_m and row_m[0] is not None:
                        id_merma_bd = int(row_m[0])

                if descontar_stock and articulo_obj is not None:
                    nuevo_stock = max(0, int(articulo_obj.stock_actual) - int(cantidad))
                    articulo_obj.stock_actual = nuevo_stock
                    articulo_obj.estado = "sin stock" if nuevo_stock <= 0 else "en bodega"
                    articulo_obj.save(update_fields=["stock_actual", "estado"])
                    _registrar_cardex_sql(
                        id_articulo=int(articulo_obj.id_articulo),
                        id_usuario=int(id_usuario),
                        tipo_sql="merma",
                        cantidad=int(cantidad),
                        stock_resultante=nuevo_stock,
                        costo_unitario=float(articulo_obj.precio or 0),
                    )
        except Exception:
            id_merma_bd = None

    registro = {
        "id": id_merma_bd or (len(_MEM_MERMAS_RESPALDO) + 1),
        "id_merma": id_merma_bd or (len(_MEM_MERMAS_RESPALDO) + 1),
        "id_articulo": id_art_bd,
        "fecha": fecha_dt.isoformat(),
        "fecha_hora": fecha_dt.isoformat(),
        "articulo": nombre_art_final,
        "responsable": responsable_nombre,
        "cantidad": int(cantidad),
        "motivo": motivo or "Otro",
        "justificacion": justificacion or "",
    }
    if id_merma_bd is None:
        _MEM_MERMAS_RESPALDO.insert(0, registro)
    return registro


def listar_mermas_sql() -> List[Dict[str, Any]]:
    """Consulta el historial de mermas combinando PostgreSQL ('merma') y respaldo local."""
    mermas: List[Dict[str, Any]] = []
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM merma LIMIT 0;")
            cols = [c[0] for c in cursor.description] if cursor.description else []
            if cols:
                cursor.execute(
                    """
                    SELECT
                        m.*,
                        COALESCE(a.nombre, CONCAT('Artículo #', m.id_articulo::text)) AS articulo_nombre,
                        COALESCE(
                            NULLIF(TRIM(CONCAT(COALESCE(u.nombres, ''), ' ', COALESCE(u.apellidos, ''))), ''),
                            u.usuario,
                            'Administrador'
                        ) AS responsable_nombre
                    FROM merma m
                    LEFT JOIN articulo a ON a.id_articulo = m.id_articulo
                    LEFT JOIN usuario u ON u.id_usuario = m.id_usuario
                    ORDER BY 1 DESC;
                    """
                )
                full_cols = [c[0] for c in cursor.description]
                for row in cursor.fetchall():
                    rec = dict(zip(full_cols, row))
                    id_val = rec.get("id_merma") or rec.get("id")
                    fecha_raw = rec.get("fecha") or rec.get("fecha_hora") or ""
                    fecha_str = (
                        fecha_raw.isoformat()
                        if hasattr(fecha_raw, "isoformat")
                        else str(fecha_raw or "")
                    )
                    mermas.append(
                        {
                            "id": id_val,
                            "id_merma": id_val,
                            "id_articulo": rec.get("id_articulo"),
                            "fecha": fecha_str,
                            "fecha_hora": fecha_str,
                            "articulo": rec.get("articulo_nombre") or f"Artículo #{rec.get('id_articulo')}",
                            "responsable": rec.get("responsable_nombre") or "Administrador",
                            "cantidad": rec.get("cantidad") or 0,
                            "motivo": rec.get("motivo") or "",
                            "justificacion": rec.get("justificacion") or rec.get("observacion") or "",
                        }
                    )
    except Exception:
        pass

    return _MEM_MERMAS_RESPALDO + mermas


def procesar_avance_obra(
    codigo_obra: str,
    porcentaje_avance: int,
    observacion: str,
    tipo_obra: str = "instalación",
    id_cliente: Optional[int] = None,
) -> Dict[str, Any]:
    """Crea o actualiza 'obra' y registra el avance en 'reporte'."""
    estado_obra = "finalizada" if porcentaje_avance >= 100 else "en proceso"
    usr_id, cli_default = _resolver_ids_obra()
    cli_id = id_cliente if id_cliente is not None else cli_default
    hoy = date.today()

    obra = Obra.objects.filter(nombre=codigo_obra, activo=True).first()
    if obra:
        obra.estado = estado_obra
        if not obra.fecha_inicio:
            obra.fecha_inicio = hoy
        if estado_obra == "finalizada" and not obra.fecha_termino:
            obra.fecha_termino = hoy
        obra.save(update_fields=["estado", "fecha_inicio", "fecha_termino"])
    else:
        obra = Obra.objects.create(
            id_usuario=usr_id,
            id_cliente=cli_id,
            nombre=codigo_obra[:150],
            tipo=tipo_obra[:20] if tipo_obra else "instalación",
            estado=estado_obra,
            fecha_inicio=hoy,
            fecha_termino=hoy if estado_obra == "finalizada" else None,
            activo=True,
        )

    if observacion:
        try:
            with connection.cursor() as cursor:
                _set_pg_usuario_sesion(cursor, usr_id)
                cursor.execute(
                    """
                    INSERT INTO reporte (id_obra, id_usuario, fecha, observaciones)
                    VALUES (%s, %s, NOW(), %s);
                    """,
                    [obra.id_obra, usr_id, observacion[:500]],
                )
        except Exception:
            pass

    return {
        "id_obra": obra.id_obra,
        "codigo": obra.nombre,
        "tipo": obra.tipo,
        "porcentaje_avance": porcentaje_avance,
        "observacion": observacion,
        "estado": "COMPLETADA" if porcentaje_avance >= 100 else "EN_EJECUCION",
        "estado_bd": obra.estado,
    }


def listar_inventario() -> List[Dict[str, Any]]:
    """Consulta los artículos activos desde la tabla 'articulo' con categoría y ubicación."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    a.id_articulo,
                    a.id_categoria,
                    a.id_ubicacion,
                    a.codigo_de_barras,
                    a.nombre,
                    a.stock_actual,
                    a.stock_critico,
                    a.unidad_de_medida,
                    a.precio,
                    a.estado,
                    COALESCE(c.nombre, 'General') AS categoria_nombre,
                    COALESCE(
                        NULLIF(TRIM(CONCAT(COALESCE(u.bodega, ''), ' - ', COALESCE(u.detalle, ''))), '-'),
                        CONCAT('Ubicación #', a.id_ubicacion::text)
                    ) AS ubicacion_nombre
                FROM articulo a
                LEFT JOIN categoria c ON c.id_categoria = a.id_categoria
                LEFT JOIN ubicacion u ON u.id_ubicacion = a.id_ubicacion
                WHERE a.activo = TRUE
                ORDER BY a.id_articulo ASC;
                """
            )
            rows = cursor.fetchall()
            return [
                {
                    "id": r[0],
                    "id_articulo": r[0],
                    "id_categoria": r[1],
                    "id_ubicacion": r[2],
                    "sku": r[3] or f"ART-{r[0]}",
                    "codigo_de_barras": r[3],
                    "nombre": r[4],
                    "stock": r[5],
                    "stock_actual": r[5],
                    "stock_critico": r[6],
                    "unidad_de_medida": r[7],
                    "precio": float(r[8]) if r[8] is not None else 0.0,
                    "estado": r[9],
                    "categoria": r[10],
                    "ubicacion": r[11],
                    "ubicacion_id": r[2],
                }
                for r in rows
            ]
    except Exception:
        qs = Articulo.objects.filter(activo=True).order_by("id_articulo")
        return [
            {
                "id": obj.id_articulo,
                "id_articulo": obj.id_articulo,
                "id_categoria": obj.id_categoria,
                "id_ubicacion": obj.id_ubicacion,
                "sku": obj.codigo_de_barras or f"ART-{obj.id_articulo}",
                "codigo_de_barras": obj.codigo_de_barras,
                "nombre": obj.nombre,
                "stock": obj.stock_actual,
                "stock_actual": obj.stock_actual,
                "stock_critico": obj.stock_critico,
                "unidad_de_medida": obj.unidad_de_medida,
                "ubicacion": f"Ubicación #{obj.id_ubicacion}",
                "ubicacion_id": obj.id_ubicacion,
                "precio": float(obj.precio),
                "estado": obj.estado,
            }
            for obj in qs
        ]


def crear_item_inventario(
    sku: str,
    nombre: str,
    stock: int,
    ubicacion: str = "Bodega Central",
    ubicacion_id: Optional[Any] = None,
    categoria_id: Optional[Any] = None,
    categoria: Optional[str] = None,
    unidad: str = "unidad",
    precio: float = 0.0,
    stock_critico: int = 5,
    usuario_ref: Optional[str] = None,
    justificacion: Optional[str] = None,
) -> Dict[str, Any]:
    """Crea o actualiza un artículo directamente en la tabla 'articulo'."""
    cat_ref = categoria_id if categoria_id not in (None, "") else categoria
    ubi_ref = ubicacion_id if ubicacion_id not in (None, "") else ubicacion
    cat_final, ubi_final = _resolver_ids_base(cat_ref, ubi_ref)
    id_usr_sesion = _resolver_id_usuario(usuario_ref)

    estado_art = "sin stock" if stock <= 0 else "en bodega"
    codigo_sku = str(sku).strip()[:20] if sku and str(sku).strip() else None
    nombre_limpio = str(nombre).strip()[:200]
    unidad_limpia = str(unidad).strip()[:25] if unidad and str(unidad).strip() else "unidad"
    justificacion_limpia = (
        str(justificacion).strip()[:500]
        if justificacion and str(justificacion).strip()
        else "Alta inicial de artículo en inventario"
    )

    try:
        precio_dec = Decimal(str(precio)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        precio_dec = Decimal("0.00")

    ahora = datetime.now(timezone.utc)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                _set_pg_usuario_sesion(cursor, id_usr_sesion)

            existente = None
            if codigo_sku:
                existente = Articulo.objects.filter(
                    codigo_de_barras=codigo_sku
                ).first()
            if not existente:
                existente = Articulo.objects.filter(
                    nombre__iexact=nombre_limpio
                ).first()

            if existente:
                existente.nombre = nombre_limpio
                existente.stock_actual = int(stock)
                existente.stock_critico = int(stock_critico)
                existente.unidad_de_medida = unidad_limpia
                existente.id_categoria = int(cat_final)
                existente.id_ubicacion = int(ubi_final)
                existente.precio = precio_dec
                existente.estado = estado_art
                existente.activo = True
                if codigo_sku:
                    existente.codigo_de_barras = codigo_sku
                existente.save()
                obj = existente
            else:
                with connection.cursor() as cursor:
                    _set_pg_usuario_sesion(cursor, id_usr_sesion)
                    cursor.execute(
                        """
                        SELECT column_name
                        FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = 'articulo';
                        """
                    )
                    cols_art = {str(r[0]) for r in cursor.fetchall()}

                    if "justificacion" in cols_art:
                        cursor.execute(
                            """
                            INSERT INTO articulo (
                                id_categoria, id_ubicacion, codigo_de_barras, nombre,
                                stock_actual, stock_critico, unidad_de_medida, precio,
                                fecha_ingreso, estado, activo, justificacion
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)
                            RETURNING id_articulo;
                            """,
                            [
                                int(cat_final),
                                int(ubi_final),
                                codigo_sku,
                                nombre_limpio,
                                int(stock),
                                int(stock_critico),
                                unidad_limpia,
                                precio_dec,
                                ahora,
                                estado_art,
                                justificacion_limpia,
                            ],
                        )
                    else:
                        cursor.execute(
                            """
                            INSERT INTO articulo (
                                id_categoria, id_ubicacion, codigo_de_barras, nombre,
                                stock_actual, stock_critico, unidad_de_medida, precio,
                                fecha_ingreso, estado, activo
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                            RETURNING id_articulo;
                            """,
                            [
                                int(cat_final),
                                int(ubi_final),
                                codigo_sku,
                                nombre_limpio,
                                int(stock),
                                int(stock_critico),
                                unidad_limpia,
                                precio_dec,
                                ahora,
                                estado_art,
                            ],
                        )
                    nuevo_id = int(cursor.fetchone()[0])
                obj = Articulo.objects.get(pk=nuevo_id)

        return {
            "id": obj.id_articulo,
            "id_articulo": obj.id_articulo,
            "id_categoria": obj.id_categoria,
            "id_ubicacion": obj.id_ubicacion,
            "sku": obj.codigo_de_barras or f"ART-{obj.id_articulo}",
            "codigo_de_barras": obj.codigo_de_barras,
            "nombre": obj.nombre,
            "stock": obj.stock_actual,
            "stock_actual": obj.stock_actual,
            "stock_critico": obj.stock_critico,
            "unidad_de_medida": obj.unidad_de_medida,
            "ubicacion": ubicacion or f"Ubicación #{obj.id_ubicacion}",
            "ubicacion_id": obj.id_ubicacion,
            "precio": float(obj.precio),
            "estado": obj.estado,
        }
    except Exception as exc:
        return {
            "error": f"Error al guardar artículo en BD: {exc}",
            "status": 400,
        }


def _registrar_cardex_sql(
    id_articulo: int,
    id_usuario: int,
    tipo_sql: str,
    cantidad: int,
    stock_resultante: int,
    costo_unitario: float,
    id_detalle_factura: Optional[int] = None,
    id_detalle_despacho: Optional[int] = None,
) -> Optional[int]:
    """Inserta movimiento en 'cardex' y devuelve id_movimiento."""
    try:
        with connection.cursor() as cursor:
            _set_pg_usuario_sesion(cursor, id_usuario)
            cursor.execute(
                """
                INSERT INTO cardex (
                    id_articulo, id_usuario, id_detalle_factura, id_detalle_despacho,
                    fecha, tipo, cantidad, stock_resultante, costo_unitario
                )
                VALUES (%s, %s, %s, %s, NOW(), %s, %s, %s, %s)
                RETURNING id_movimiento;
                """,
                [
                    id_articulo,
                    id_usuario,
                    id_detalle_factura,
                    id_detalle_despacho,
                    tipo_sql,
                    cantidad,
                    stock_resultante,
                    costo_unitario,
                ],
            )
            row = cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else None
    except Exception:
        return None


def listar_movimientos_cardex() -> List[Dict[str, Any]]:
    """Consulta el historial de movimientos desde 'cardex' con detalle_despacho y detalle_factura."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    c.id_movimiento,
                    c.id_articulo,
                    c.id_usuario,
                    c.id_detalle_factura,
                    c.id_detalle_despacho,
                    c.fecha,
                    c.tipo,
                    c.cantidad,
                    c.stock_resultante,
                    c.costo_unitario,
                    a.nombre,
                    a.codigo_de_barras,
                    u.usuario,
                    dd.id_despacho,
                    dd.cantidad AS cantidad_detalle_despacho,
                    d.boleta AS boleta_despacho,
                    d.fecha_despacho,
                    d.direccion_entrega,
                    df.id_factura,
                    df.cantidad AS cantidad_detalle_factura,
                    df.precio_unitario AS precio_detalle_factura,
                    f.numero AS numero_factura,
                    f.fecha_compra,
                    f.comprobante AS comprobante_factura
                FROM cardex c
                JOIN articulo a ON a.id_articulo = c.id_articulo
                JOIN usuario u ON u.id_usuario = c.id_usuario
                LEFT JOIN detalle_despacho dd ON dd.id_detalle = c.id_detalle_despacho
                LEFT JOIN despacho d ON d.id_despacho = dd.id_despacho
                LEFT JOIN detalle_factura df ON df.id_detalle = c.id_detalle_factura
                LEFT JOIN factura f ON f.id_factura = df.id_factura
                ORDER BY c.fecha DESC, c.id_movimiento DESC;
                """
            )
            rows = cursor.fetchall()
            movimientos: List[Dict[str, Any]] = []
            for r in rows:
                id_desp = r[13]
                boleta_desp = r[15]
                id_fac = r[18]
                num_fac = r[21]

                if num_fac:
                    ref_doc = f"FAC {num_fac}"
                elif boleta_desp:
                    ref_doc = f"BOL {boleta_desp}"
                elif id_desp is not None:
                    ref_doc = f"DESP #{id_desp}"
                elif id_fac is not None:
                    ref_doc = f"FAC #{id_fac}"
                else:
                    ref_doc = "Registro sistema"

                movimientos.append(
                    {
                        "id_movimiento": r[0],
                        "id_articulo": r[1],
                        "id_usuario": r[2],
                        "id_detalle_factura": r[3],
                        "id_detalle_despacho": r[4],
                        "fecha": r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
                        "tipo": r[6],
                        "cantidad": r[7],
                        "stock_resultante": r[8],
                        "costo_unitario": float(r[9]) if r[9] is not None else 0.0,
                        "articulo": r[10],
                        "sku": r[11] or f"ART-{r[1]}",
                        "usuario": r[12],
                        "id_despacho": id_desp,
                        "cantidad_detalle_despacho": r[14],
                        "boleta_despacho": boleta_desp or "",
                        "despacho": f"#{id_desp}" if id_desp is not None else "",
                        "fecha_despacho": str(r[16]) if r[16] is not None else "",
                        "direccion_entrega": r[17] or "",
                        "id_factura": id_fac,
                        "cantidad_detalle_factura": r[19],
                        "precio_detalle_factura": float(r[20]) if r[20] is not None else 0.0,
                        "numero_factura": num_fac or "",
                        "factura": num_fac or (f"#{id_fac}" if id_fac is not None else ""),
                        "fecha_compra": str(r[22]) if r[22] is not None else "",
                        "comprobante_factura": r[23] or "",
                        "referencia": ref_doc,
                    }
                )
            return movimientos
    except Exception:
        return []


def listar_solicitudes_sql() -> List[Dict[str, Any]]:
    """Consulta solicitudes agrupadas con su lista de 'detalles' desde 'solicitud_articulo'."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'solicitud_articulo';
                """
            )
            cols_sol = {str(r[0]) for r in cursor.fetchall()}

            if "estado" in cols_sol:
                expr_estado = "COALESCE(NULLIF(TRIM(s.estado::text), ''), 'PENDIENTE')"
            elif "estado_solicitud" in cols_sol:
                expr_estado = "COALESCE(NULLIF(TRIM(s.estado_solicitud::text), ''), 'PENDIENTE')"
            else:
                expr_estado = "'PENDIENTE'"

            for col_obs in (
                "comentarios",
                "comentario",
                "observaciones",
                "observacion",
                "detalle",
                "justificacion",
                "motivo",
            ):
                if col_obs in cols_sol:
                    expr_obs = f"COALESCE(s.{col_obs}::text, '')"
                    break
            else:
                expr_obs = "''"

            expr_fecha = "s.fecha" if "fecha" in cols_sol else "NULL"

            cursor.execute(
                f"""
                SELECT s.id_solicitud, s.id_usuario, s.id_obra, {expr_fecha} AS fecha,
                       {expr_obs} AS obs_texto,
                       {expr_estado} AS estado,
                       ds.id_detalle, ds.id_articulo, ds.cantidad,
                       a.nombre, a.codigo_de_barras
                FROM solicitud_articulo s
                LEFT JOIN detalle_solicitud ds ON ds.id_solicitud = s.id_solicitud
                LEFT JOIN articulo a ON a.id_articulo = ds.id_articulo
                ORDER BY s.id_solicitud DESC, ds.id_detalle ASC;
                """
            )
            rows = cursor.fetchall()

            agrupadas: Dict[int, Dict[str, Any]] = {}
            orden_ids: List[int] = []

            for r in rows:
                id_sol = int(r[0])
                fecha_iso = (
                    r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3] or "")
                )
                obs_txt = r[4] or ""
                estado_txt = str(r[5] or "PENDIENTE").upper()

                if id_sol not in agrupadas:
                    orden_ids.append(id_sol)
                    agrupadas[id_sol] = {
                        "id": id_sol,
                        "id_solicitud": id_sol,
                        "id_usuario": r[1],
                        "id_obra": r[2],
                        "fecha": fecha_iso,
                        "comentarios": obs_txt,
                        "observacion": obs_txt,
                        "estado": estado_txt,
                        "id_detalle": r[6],
                        "id_articulo": r[7],
                        "cantidad": r[8],
                        "articulo": r[9],
                        "sku": r[10] or (f"ART-{r[7]}" if r[7] is not None else ""),
                        "detalles": [],
                        "items": [],
                    }

                if r[6] is not None or r[7] is not None:
                    detalle_item = {
                        "id_detalle": r[6],
                        "id_articulo": r[7],
                        "cantidad": r[8],
                        "articulo": r[9],
                        "nombre": r[9],
                        "sku": r[10] or (f"ART-{r[7]}" if r[7] is not None else ""),
                    }
                    agrupadas[id_sol]["detalles"].append(detalle_item)
                    agrupadas[id_sol]["items"].append(detalle_item)

            return [agrupadas[sid] for sid in orden_ids]
    except Exception:
        return []


def crear_solicitud_sql(
    sku_o_id: Any,
    cantidad: Any,
    observacion: Any = "",
    usuario_ref: Any = "",
    id_obra: Any = None,
) -> Dict[str, Any]:
    """Crea un registro en 'solicitud_articulo' y su línea en 'detalle_solicitud'."""
    if isinstance(usuario_ref, dict):
        usuario_ref = (
            usuario_ref.get("id_usuario")
            or usuario_ref.get("usuario")
            or usuario_ref.get("email")
            or ""
        )
    id_usuario = _resolver_id_usuario(
        str(usuario_ref).strip() if usuario_ref is not None else ""
    )

    if isinstance(id_obra, dict):
        id_obra = id_obra.get("id_obra") or id_obra.get("id")
    if id_obra in (None, ""):
        obra_activa = Obra.objects.filter(activo=True).order_by("id_obra").first()
        id_obra_int = int(obra_activa.id_obra) if obra_activa else 1
    else:
        try:
            id_obra_int = int(str(id_obra).strip())
        except (TypeError, ValueError):
            return {"error": "id_obra debe ser entero.", "status": 400}

    if isinstance(sku_o_id, dict):
        sku_o_id = (
            sku_o_id.get("sku")
            or sku_o_id.get("codigo_de_barras")
            or sku_o_id.get("id_articulo")
            or sku_o_id.get("id")
            or ""
        )
    sku_str = str(sku_o_id or "").strip()

    try:
        cantidad_int = int(cantidad)
    except (TypeError, ValueError):
        return {"error": "cantidad debe ser entero.", "status": 400}

    if not sku_str or cantidad_int <= 0:
        return {"error": "Datos de solicitud inválidos.", "status": 400}

    if isinstance(observacion, (dict, list)):
        obs_str = json.dumps(observacion, ensure_ascii=False)
    else:
        obs_str = str(observacion or "").strip()

    articulo = (
        Articulo.objects.filter(codigo_de_barras__iexact=sku_str, activo=True).first()
        or Articulo.objects.filter(nombre__iexact=sku_str, activo=True).first()
    )
    if not articulo and sku_str.isdigit():
        articulo = Articulo.objects.filter(
            id_articulo=int(sku_str), activo=True
        ).first()

    if not articulo:
        return {"error": f"Artículo '{sku_str}' no encontrado.", "status": 404}

    id_solicitud = None
    id_detalle = None
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                _set_pg_usuario_sesion(cursor, id_usuario)

                cursor.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = 'solicitud_articulo';
                    """
                )
                cols_sol = {str(r[0]) for r in cursor.fetchall()}

                candidatos_sol: Dict[str, Any] = {
                    "id_usuario": int(id_usuario),
                    "id_obra": int(id_obra_int),
                    "fecha": datetime.now(timezone.utc),
                    "comentarios": obs_str[:500],
                    "comentario": obs_str[:500],
                    "observaciones": obs_str[:500],
                    "observacion": obs_str[:500],
                    "detalle": obs_str[:500],
                    "justificacion": obs_str[:500],
                    "motivo": obs_str[:500],
                }
                cols_insert = [
                    k for k, v in candidatos_sol.items() if k in cols_sol and v is not None
                ]
                vals_insert = [candidatos_sol[k] for k in cols_insert]
                placeholders = ", ".join(["%s"] * len(cols_insert))

                cursor.execute(
                    f"INSERT INTO solicitud_articulo ({', '.join(cols_insert)}) VALUES ({placeholders}) RETURNING id_solicitud;",
                    vals_insert,
                )
                id_solicitud = int(cursor.fetchone()[0])

                cursor.execute(
                    """
                    INSERT INTO detalle_solicitud (id_solicitud, id_articulo, cantidad)
                    VALUES (%s, %s, %s)
                    RETURNING id_detalle;
                    """,
                    [int(id_solicitud), int(articulo.id_articulo), int(cantidad_int)],
                )
                id_detalle = int(cursor.fetchone()[0])
    except Exception as exc:
        return {"error": f"Error al guardar solicitud: {exc}", "status": 500}

    return {
        "status": 201,
        "solicitud": {
            "id": id_solicitud,
            "id_solicitud": id_solicitud,
            "id_detalle": id_detalle,
            "id_obra": id_obra_int,
            "id_articulo": articulo.id_articulo,
            "sku": articulo.codigo_de_barras or f"ART-{articulo.id_articulo}",
            "cantidad": cantidad_int,
            "observacion": obs_str,
            "comentarios": obs_str,
            "estado": "PENDIENTE",
        },
    }


def _guardar_telemetria_nosql(documento: Dict[str, Any]) -> Dict[str, Any]:
    """Enruta lecturas de telemetría hacia MongoDB (o respaldo local si no hay MONGO_URI)."""
    doc_serializable = json.loads(json.dumps(documento, default=str))
    mongo_uri = os.getenv("MONGO_URI", "").strip()
    if mongo_uri:
        try:
            from pymongo import MongoClient  # type: ignore

            client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
            db = client.get_default_database()
            col = db["telemetria_sensores"]
            res = col.insert_one(doc_serializable)
            doc_serializable["_id"] = str(res.inserted_id)
            return doc_serializable
        except Exception:
            pass

    doc_serializable.setdefault("_id", str(uuid.uuid4()))
    _MEM_TELEMETRIA_MONGO.append(doc_serializable)
    return doc_serializable


def orquestar_movimiento_bodega(
    sku: str,
    tipo: str,
    cantidad: int,
    precio_neto: int,
    usuario: str,
    telemetria: Dict[str, Any],
) -> Dict[str, Any]:
    """Actualiza 'articulo', registra en 'cardex' (o 'merma') y guarda telemetría."""
    tipo_upper = tipo.strip().upper()
    tipo_sql = _normalizar_tipo_cardex(tipo_upper)
    id_usuario = _resolver_id_usuario(usuario)

    articulo = (
        Articulo.objects.filter(codigo_de_barras__iexact=sku, activo=True).first()
        or Articulo.objects.filter(nombre__iexact=sku, activo=True).first()
    )
    if not articulo and sku.isdigit():
        articulo = Articulo.objects.filter(id_articulo=int(sku), activo=True).first()

    if not articulo:
        return {"error": f"Artículo '{sku}' no encontrado.", "status": 404}

    stock_actual = int(articulo.stock_actual or 0)
    if tipo_upper == "INGRESO":
        nuevo_stock = stock_actual + cantidad
    elif tipo_upper in ("EGRESO", "SALIDA", "MERMA"):
        if stock_actual < cantidad:
            return {
                "error": f"Stock insuficiente para '{sku}' (disponible: {stock_actual}).",
                "status": 409,
            }
        nuevo_stock = stock_actual - cantidad
    else:
        nuevo_stock = cantidad

    costo_unit = float(precio_neto) if precio_neto > 0 else float(articulo.precio or 0)

    try:
        with transaction.atomic():
            articulo.stock_actual = nuevo_stock
            articulo.estado = "sin stock" if nuevo_stock <= 0 else "en bodega"
            if precio_neto > 0:
                articulo.precio = Decimal(str(precio_neto)).quantize(Decimal("0.01"))
            articulo.save(update_fields=["stock_actual", "estado", "precio"])

            id_movimiento = _registrar_cardex_sql(
                id_articulo=int(articulo.id_articulo),
                id_usuario=id_usuario,
                tipo_sql=tipo_sql,
                cantidad=cantidad,
                stock_resultante=nuevo_stock,
                costo_unitario=costo_unit,
            )
    except Exception as exc:
        return {"error": f"Error al orquestar movimiento: {exc}", "status": 500}

    doc_telemetria = _guardar_telemetria_nosql(
        {
            "sku": articulo.codigo_de_barras or f"ART-{articulo.id_articulo}",
            "id_articulo": articulo.id_articulo,
            "tipo": tipo_upper,
            "cantidad": cantidad,
            "stock_resultante": nuevo_stock,
            "usuario": usuario,
            "telemetria": telemetria,
            "fecha": datetime.now(timezone.utc).isoformat(),
        }
    )

    return {
        "status": 200,
        "mensaje": "Movimiento orquestado correctamente.",
        "id_movimiento": id_movimiento,
        "sku": articulo.codigo_de_barras or f"ART-{articulo.id_articulo}",
        "stock_actual": nuevo_stock,
        "telemetria": doc_telemetria,
    }


def buscar_inventario_filtrado(
    q: str = "",
    ubicacion: str = "",
    stock_critico: bool = False,
) -> List[Dict[str, Any]]:
    """Filtra artículos activos por texto, ubicación o condición de stock crítico."""
    items = listar_inventario()
    q_low = (q or "").strip().lower()
    ubi_low = (ubicacion or "").strip().lower()

    filtrados: List[Dict[str, Any]] = []
    for item in items:
        if stock_critico and int(item.get("stock_actual", 0)) > int(
            item.get("stock_critico", 0)
        ):
            continue
        if ubi_low and ubi_low not in str(item.get("ubicacion", "")).lower():
            continue
        if q_low and not any(
            q_low in str(item.get(campo, "")).lower()
            for campo in ("sku", "codigo_de_barras", "nombre", "categoria", "ubicacion")
        ):
            continue
        filtrados.append(item)
    return filtrados


def sincronizar_lote_offline(
    operaciones: List[Dict[str, Any]],
    usuario: str = "movil@fyag.cl",
) -> Dict[str, Any]:
    """Procesa operaciones pendientes acumuladas sin conexión de forma idempotente."""
    procesadas = 0
    omitidas_duplicadas = 0
    errores: List[Dict[str, Any]] = []

    for idx, op in enumerate(operaciones):
        if not isinstance(op, dict):
            errores.append({"indice": idx, "error": "Operación no es un objeto válido."})
            continue

        op_uuid = str(op.get("uuid") or op.get("id_operacion") or "").strip()
        if op_uuid:
            if op_uuid in _SYNC_UUIDS_PROCESADOS:
                omitidas_duplicadas += 1
                continue
            _SYNC_UUIDS_PROCESADOS.add(op_uuid)

        sku = str(op.get("sku") or op.get("id_articulo") or "").strip()
        tipo = str(op.get("tipo") or "INGRESO").strip()
        try:
            cantidad = int(op.get("cantidad", 0))
            precio_neto = int(op.get("precio_neto", 0))
        except (TypeError, ValueError):
            errores.append({"indice": idx, "error": "cantidad o precio_neto inválido."})
            continue

        telemetria = op.get("telemetria") if isinstance(op.get("telemetria"), dict) else {}
        res = orquestar_movimiento_bodega(
            sku=sku,
            tipo=tipo,
            cantidad=cantidad,
            precio_neto=precio_neto,
            usuario=str(op.get("usuario") or usuario),
            telemetria=telemetria,
        )
        if int(res.get("status", 200)) >= 400:
            errores.append({"indice": idx, "sku": sku, "error": res.get("error")})
        else:
            procesadas += 1

    return {
        "total_recibidas": len(operaciones),
        "procesadas": procesadas,
        "omitidas_duplicadas": omitidas_duplicadas,
        "errores": errores,
    }