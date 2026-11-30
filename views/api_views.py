"""Capa Vista (MVC): Endpoints REST de salud, obras, inventario, orquestación dual y sync offline."""

from datetime import date
import json
from datetime import date, datetime, timezone
import unicodedata
from typing import Any

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from models.seguridad_model import hash_password

from controllers.rbac_xss_controller import (
    RBAC_MATRIX,
    normalizar_rol_rbac,
    require_rbac,
    sanitize_text_input,
)
from models.orden_obra_model import (
    _registrar_cardex_sql,
    _registrar_merma_sql,
    buscar_inventario_filtrado,
    crear_item_inventario,
    crear_solicitud_sql,
    listar_inventario,
    listar_mermas_sql,
    listar_movimientos_cardex,
    listar_solicitudes_sql,
    orquestar_movimiento_bodega,
    procesar_avance_obra,
    sincronizar_lote_offline,
)


def _norm_tipo_cardex(valor: str) -> str:
    """Normaliza tipos de movimiento sin tildes ni mayúsculas para filtros."""
    return "".join(
        ch
        for ch in unicodedata.normalize("NFD", str(valor or "").strip().lower())
        if unicodedata.category(ch) != "Mn"
    )


def _columnas_tabla_pg(nombre_tabla: str) -> set[str]:
    """Obtiene los nombres de columnas de una tabla en PostgreSQL."""
    if not nombre_tabla:
        return set()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = %s;
                """,
                [nombre_tabla],
            )
            return {str(r[0]) for r in cursor.fetchall()}
    except Exception:
        return set()


def _resolver_id_usuario_despacho(request: Any) -> int | None:
    """Resuelve id_usuario desde JWT (request.jwt_payload o header Authorization), request.user o BD."""
    jwt_payload = getattr(request, "jwt_payload", None) or {}

    # Si el middleware no pobló request.jwt_payload, decodificar directo desde el header Bearer
    if not jwt_payload:
        auth_header = ""
        if hasattr(request, "headers"):
            auth_header = request.headers.get("Authorization", "")
        elif hasattr(request, "META"):
            auth_header = request.META.get("HTTP_AUTHORIZATION", "")

        if auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            try:
                import base64

                partes = token.split(".")
                if len(partes) >= 2:
                    b64 = partes[1] + "=" * (-len(partes[1]) % 4)
                    jwt_payload = json.loads(base64.urlsafe_b64decode(b64).decode("utf-8"))
            except Exception:
                jwt_payload = {}

    for clave in ("id_usuario", "user_id", "sub", "id"):
        val = jwt_payload.get(clave)
        if val is not None:
            try:
                return int(val)
            except (TypeError, ValueError):
                pass

    # Buscar por correo/usuario si el token trae email/username en lugar de id numérico
    ident = jwt_payload.get("email") or jwt_payload.get("correo_electronico") or jwt_payload.get("usuario")
    if ident:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id_usuario FROM usuario
                    WHERE activo = TRUE
                      AND (LOWER(TRIM(correo_electronico)) = LOWER(%s) OR LOWER(TRIM(usuario)) = LOWER(%s))
                    LIMIT 1;
                    """,
                    [str(ident).strip(), str(ident).strip()],
                )
                row = cursor.fetchone()
                if row and row[0] is not None:
                    return int(row[0])
        except Exception:
            pass

    user_obj = getattr(request, "user", None)
    if getattr(user_obj, "is_authenticated", False) and getattr(user_obj, "pk", None):
        try:
            return int(user_obj.pk)
        except (TypeError, ValueError):
            pass

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id_usuario FROM usuario WHERE activo = TRUE ORDER BY id_usuario ASC LIMIT 1;"
            )
            row = cursor.fetchone()
            if row and row[0] is not None:
                return int(row[0])
    except Exception:
        pass
    return None


def _extraer_justificacion(data: dict[str, Any]) -> str:
    """Extrae motivo o justificación si viene en la petición."""
    if not isinstance(data, dict):
        return ""
    for clave in ("justificacion", "motivo", "razon_cambio", "observacion_autorizacion"):
        val = data.get(clave)
        if val is not None:
            limpio = sanitize_text_input(str(val).strip())
            if limpio:
                return limpio
    return ""


def _normalizar_accion_enum(accion: str) -> str:
    """Normaliza la acción al enum accion_autorizacion ('modificar' o 'eliminar')."""
    acc = sanitize_text_input(str(accion or "").strip()).lower()
    if acc in ("eliminar", "eliminacion", "borrar", "delete"):
        return "eliminar"
    return "modificar"


def _encolar_autorizacion_supabase(
    request: Any,
    tabla_afectada: str,
    pk_col: str,
    id_registro: int,
    accion: str,
    justificacion: str,
    datos_propuestos: dict[str, Any],
    etiqueta_registro: str = "",
) -> JsonResponse:
    """Guarda o actualiza la solicitud pendiente en Supabase (tabla autorizacion) sin alterar aún la tabla maestra."""
    if not justificacion or len(justificacion.strip()) < 5:
        return JsonResponse(
            {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
            status=400,
        )

    id_solicitante = _resolver_id_usuario_despacho(request) or 1
    tabla_norm = tabla_afectada.strip().lower()
    accion_norm = _normalizar_accion_enum(accion)
    just_limpia = sanitize_text_input(justificacion.strip())[:500]

    payload_json = {
        **datos_propuestos,
        "id_registro": int(id_registro),
        "pk_col": pk_col,
    }
    payload_json.pop("justificacion", None)

    detalle = f" ({etiqueta_registro})" if etiqueta_registro else ""
    motivo_resumen = f"{accion_norm.capitalize()} en {tabla_norm} #{id_registro}{detalle}"[:255]

    cols_aut = _columnas_tabla_pg("autorizacion")
    if not cols_aut:
        return JsonResponse({"error": "La tabla 'autorizacion' no existe en Supabase."}, status=500)

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_solicitante)])

                if "id_solicitante" in cols_aut and "tabla_afectada" in cols_aut:
                    cursor.execute(
                        """
                        SELECT id_autorizacion
                        FROM autorizacion
                        WHERE LOWER(tabla_afectada) = LOWER(%s)
                          AND id_solicitante = %s
                          AND accion::text = %s
                          AND LOWER(estado::text) = 'pendiente'
                        ORDER BY id_autorizacion DESC
                        LIMIT 1;
                        """,
                        [tabla_norm, int(id_solicitante), accion_norm],
                    )
                    existente = cursor.fetchone()
                    if existente and existente[0] is not None:
                        id_aut = int(existente[0])
                        cursor.execute(
                            """
                            UPDATE autorizacion
                            SET motivo = %s,
                                justificacion = %s,
                                datos_propuestos = %s::jsonb,
                                fecha_solicitud = CURRENT_DATE
                            WHERE id_autorizacion = %s;
                            """,
                            [
                                motivo_resumen,
                                just_limpia,
                                json.dumps(payload_json, ensure_ascii=False),
                                id_aut,
                            ],
                        )
                    else:
                        cursor.execute(
                            """
                            INSERT INTO autorizacion (
                                id_movimiento,
                                id_solicitante,
                                id_autorizador,
                                tabla_afectada,
                                accion,
                                motivo,
                                justificacion,
                                datos_propuestos,
                                estado,
                                ejecutada,
                                fecha_solicitud,
                                fecha_resolucion
                            )
                            VALUES (
                                NULL, %s, NULL, %s, %s, %s, %s, %s::jsonb, 'pendiente', FALSE, CURRENT_DATE, NULL
                            )
                            RETURNING id_autorizacion;
                            """,
                            [
                                int(id_solicitante),
                                tabla_norm[:100],
                                accion_norm,
                                motivo_resumen,
                                just_limpia,
                                json.dumps(payload_json, ensure_ascii=False),
                            ],
                        )
                        id_aut = int(cursor.fetchone()[0])
                else:
                    candidatos = {
                        "id_solicitante": int(id_solicitante),
                        "id_usuario": int(id_solicitante),
                        "tabla_afectada": tabla_norm[:100],
                        "modulo": tabla_norm.upper(),
                        "id_registro": int(id_registro),
                        "accion": accion_norm,
                        "motivo": motivo_resumen,
                        "justificacion": just_limpia,
                        "datos_propuestos": json.dumps(payload_json, ensure_ascii=False),
                        "estado": "pendiente",
                        "ejecutada": False,
                    }
                    c_list = [k for k in candidatos if k in cols_aut]
                    v_list = [candidatos[k] for k in c_list]
                    ph = ["%s::jsonb" if k == "datos_propuestos" else "%s" for k in c_list]
                    pk_aut = "id_autorizacion" if "id_autorizacion" in cols_aut else "id"
                    cursor.execute(
                        f"INSERT INTO autorizacion ({', '.join(c_list)}) VALUES ({', '.join(ph)}) RETURNING {pk_aut};",
                        v_list,
                    )
                    id_aut = int(cursor.fetchone()[0])

        return JsonResponse(
            {
                "requiere_autorizacion": True,
                "pendiente_autorizacion": True,
                "id_autorizacion": id_aut,
                "estado": "pendiente",
                "mensaje": "Solicitud enviada al Administrador para su validación.",
            },
            status=202,
        )
    except Exception as exc:
        return JsonResponse(
            {"error": f"Error al registrar solicitud en Supabase: {exc}"},
            status=500,
        )

def _ejecutar_cambio_autorizado(
    cursor: Any, tabla_afectada: str, accion: str, datos: dict[str, Any]
) -> None:
    """Ejecuta en Supabase la modificación o eliminación aprobada por el Administrador."""
    tabla = tabla_afectada.strip().lower()
    acc = _normalizar_accion_enum(accion)
    id_registro = datos.get("id_registro") or datos.get("id")

    pk_map = {
        "proveedor": "id_proveedor",
        "cliente": "id_cliente",
        "categoria": "id_categoria",
        "ubicacion": "id_ubicacion",
        "articulo": "id_articulo",
        "obra": "id_obra",
        "usuario": "id_usuario",
    }
    if tabla not in pk_map or id_registro is None:
        raise ValueError(f"Datos insuficientes para aplicar cambio en '{tabla}'.")

    pk_col = datos.get("pk_col") or pk_map[tabla]
    cols_validas = _columnas_tabla_pg(tabla)

    if acc == "eliminar":
        if "activo" in cols_validas:
            cursor.execute(
                f"UPDATE {tabla} SET activo = FALSE WHERE {pk_col} = %s;",
                [int(id_registro)],
            )
        else:
            cursor.execute(
                f"DELETE FROM {tabla} WHERE {pk_col} = %s;",
                [int(id_registro)],
            )
        return

    sets: list[str] = []
    params: list[Any] = []
    for campo, valor in datos.items():
        if campo in ("id_registro", "id", "pk_col", "justificacion", "motivo"):
            continue
        if campo in cols_validas and campo != pk_col:
            val_limpio = sanitize_text_input(str(valor).strip()) if isinstance(valor, str) else valor
            sets.append(f"{campo} = %s")
            params.append(val_limpio)

    if sets:
        params.append(int(id_registro))
        cursor.execute(f"UPDATE {tabla} SET {', '.join(sets)} WHERE {pk_col} = %s;", params)


def health_check(request):
    """GET /api/v1/health/ -> verifica estado del backend y conexión a base de datos."""
    db_ok = False
    db_engine = connection.vendor
    db_error = None
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1;")
            row = cursor.fetchone()
            db_ok = row is not None and row[0] == 1
    except Exception as exc:
        db_error = str(exc)

    status_code = 200 if db_ok else 503
    payload = {
        "service": "proyecto-alpha-backend",
        "status": "ok" if db_ok else "degraded",
        "database": {
            "connected": db_ok,
            "engine": db_engine,
        },
    }
    if db_error:
        payload["database"]["error"] = db_error

    return JsonResponse(payload, status=status_code)


def api_health(request: Any) -> JsonResponse:
    """Endpoint de salud del API de Inventario y Obras."""
    return JsonResponse(
        {
            "service": "proyecto-alpha-inventario-api",
            "status": "ok",
            "version": "v1",
        },
        status=200,
    )


@csrf_exempt
@require_rbac("obras_mantencion", "C")
def registrar_avance_obra(request: Any) -> JsonResponse:
    """POST /api/v1/obras/avance/ -> registra o actualiza obra y su reporte."""
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    codigo_obra = sanitize_text_input(str(data.get("codigo_obra", "")).strip())
    observacion = sanitize_text_input(str(data.get("observacion", "")).strip())
    tipo_obra = sanitize_text_input(str(data.get("tipo", "instalación")).strip())
    porcentaje_raw = data.get("porcentaje_avance", 0)
    id_cliente_raw = data.get("id_cliente")

    id_cliente = None
    if id_cliente_raw is not None:
        try:
            id_cliente = int(id_cliente_raw)
        except (TypeError, ValueError):
            return JsonResponse({"error": "id_cliente debe ser entero."}, status=400)

    try:
        porcentaje = int(porcentaje_raw)
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "porcentaje_avance debe ser entero."}, status=400
        )

    if not codigo_obra:
        return JsonResponse(
            {"error": "codigo_obra es obligatorio."}, status=400
        )
    if porcentaje < 0 or porcentaje > 100:
        return JsonResponse(
            {"error": "porcentaje_avance debe estar entre 0 y 100."},
            status=400,
        )

    kwargs_obra: dict[str, Any] = {}
    if "tipo" in data and data.get("tipo"):
        kwargs_obra["tipo_obra"] = tipo_obra
    if id_cliente is not None:
        kwargs_obra["id_cliente"] = id_cliente

    obra = procesar_avance_obra(codigo_obra, porcentaje, observacion, **kwargs_obra)

    raw_id = obra.get("id_obra") if isinstance(obra, dict) else getattr(obra, "id_obra", None)
    raw_codigo = obra.get("codigo") if isinstance(obra, dict) else getattr(obra, "codigo", None)
    raw_pct = (
        obra.get("porcentaje_avance")
        if isinstance(obra, dict)
        else getattr(obra, "porcentaje_avance", None)
    )
    raw_obs = (
        obra.get("observacion")
        if isinstance(obra, dict)
        else getattr(obra, "observacion", None)
    )
    raw_est = obra.get("estado") if isinstance(obra, dict) else getattr(obra, "estado", None)

    return JsonResponse(
        {
            "id_obra": (
                raw_id if isinstance(raw_id, int) and not isinstance(raw_id, bool) else None
            ),
            "codigo_obra": raw_codigo if isinstance(raw_codigo, str) else codigo_obra,
            "porcentaje_avance": (
                raw_pct
                if isinstance(raw_pct, int) and not isinstance(raw_pct, bool)
                else porcentaje
            ),
            "observacion": raw_obs if isinstance(raw_obs, str) else observacion,
            "estado": raw_est if isinstance(raw_est, str) else "EN_EJECUCION",
        },
        status=201,
    )


@require_rbac("inventario_bodega", "R")
def api_listar_inventario(request: Any) -> JsonResponse:
    """GET /api/v1/inventario/items/ -> lista insumos en bodega."""
    items = listar_inventario()
    return JsonResponse({"items": items, "total": len(items)}, status=200)


@csrf_exempt
@require_rbac("inventario_bodega", "C")
def api_crear_inventario(request: Any) -> JsonResponse:
    """POST /api/v1/inventario/items/crear/ -> crea o actualiza item sanitizado."""
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    sku = sanitize_text_input(
        str(data.get("sku", data.get("codigo_de_barras", ""))).strip()
    )
    nombre = sanitize_text_input(str(data.get("nombre", "")).strip())
    ubicacion = sanitize_text_input(
        str(data.get("ubicacion", "Bodega Central")).strip()
    )
    unidad = sanitize_text_input(
        str(data.get("unidad_de_medida", data.get("unidad", "unidad"))).strip()
    )

    try:
        stock = int(data.get("stock", data.get("stock_actual", 0)))
        stock_critico = int(data.get("stock_critico", 5))
        precio = float(data.get("precio", 0.0))
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "stock, stock_critico y precio deben ser numéricos."}, status=400
        )

    if not sku or not nombre or stock < 0:
        return JsonResponse(
            {"error": "Datos de inventario inválidos."}, status=400
        )

    jwt_payload = getattr(request, "jwt_payload", {}) or {}
    usuario_ref = sanitize_text_input(
        str(
            data.get("usuario")
            or jwt_payload.get("usuario")
            or jwt_payload.get("sub")
            or jwt_payload.get("email")
            or ""
        ).strip()
    )

    creado = crear_item_inventario(
        sku=sku,
        nombre=nombre,
        stock=stock,
        ubicacion=ubicacion,
        ubicacion_id=data.get("id_ubicacion", data.get("ubicacion_id")),
        categoria_id=data.get("id_categoria", data.get("categoria_id")),
        categoria=data.get("categoria"),
        unidad=unidad,
        precio=precio,
        stock_critico=stock_critico,
        usuario_ref=usuario_ref or None,
    )
    if isinstance(creado, dict) and creado.get("error"):
        return JsonResponse(
            {"error": creado["error"]},
            status=int(creado.get("status", 400)),
        )
    return JsonResponse({"item": creado}, status=201)


@require_rbac("inventario_bodega", "R")
def api_buscar_inventario(request: Any) -> JsonResponse:
    """GET /api/v1/inventario/search/?q=...&ubicacion=...&stock_critico=true"""
    q = sanitize_text_input(str(request.GET.get("q", "")).strip())
    ubicacion = sanitize_text_input(str(request.GET.get("ubicacion", "")).strip())
    stock_critico = str(request.GET.get("stock_critico", "")).lower() == "true"

    resultados = buscar_inventario_filtrado(q, ubicacion, stock_critico)
    return JsonResponse({"resultados": resultados, "total": len(resultados)}, status=200)


@csrf_exempt
def api_categorias(request: Any) -> JsonResponse:
    """GET/POST /api/v1/categorias/ -> lista o crea categorías activas."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        if "R" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (R)."},
                status=403,
            )

        categorias: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id_categoria, nombre, activo
                    FROM categoria
                    WHERE activo = TRUE
                    ORDER BY nombre ASC;
                    """
                )
                for row in cursor.fetchall():
                    categorias.append(
                        {
                            "id": row[0],
                            "id_categoria": row[0],
                            "nombre": row[1],
                            "activo": row[2],
                        }
                    )
        except Exception:
            categorias = []

        return JsonResponse({"categorias": categorias, "total": len(categorias)}, status=200)

    if request.method == "POST":
        if "C" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        nombre = sanitize_text_input(
            str(data.get("nombre", data.get("categoria", data.get("name", "")))).strip()
        )
        if not nombre:
            return JsonResponse({"error": "El nombre de la categoría es obligatorio."}, status=400)

        id_categoria_bd = None
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id_categoria
                    FROM categoria
                    WHERE LOWER(nombre) = LOWER(%s)
                    ORDER BY id_categoria ASC
                    LIMIT 1;
                    """,
                    [nombre[:100]],
                )
                fila_existente = cursor.fetchone()
                if fila_existente and fila_existente[0] is not None:
                    id_categoria_bd = int(fila_existente[0])
                    cursor.execute(
                        """
                        UPDATE categoria
                        SET activo = TRUE
                        WHERE id_categoria = %s;
                        """,
                        [id_categoria_bd],
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO categoria (nombre, activo)
                        VALUES (%s, TRUE)
                        RETURNING id_categoria;
                        """,
                        [nombre[:100]],
                    )
                    id_categoria_bd = int(cursor.fetchone()[0])
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al guardar categoría en BD: {exc}"}, status=500
            )

        nueva_categoria = {
            "id": id_categoria_bd,
            "id_categoria": id_categoria_bd,
            "nombre": nombre,
            "activo": True,
        }
        return JsonResponse(
            {"categoria": nueva_categoria, "mensaje": "Categoría creada correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_ubicaciones(request: Any) -> JsonResponse:
    """GET/POST /api/v1/ubicaciones/ -> lista o crea ubicaciones activas."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        if "R" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (R)."},
                status=403,
            )

        ubicaciones: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id_ubicacion, bodega, detalle, activo
                    FROM ubicacion
                    WHERE activo = TRUE
                    ORDER BY bodega ASC, detalle ASC;
                    """
                )
                for row in cursor.fetchall():
                    ubicaciones.append(
                        {
                            "id": row[0],
                            "id_ubicacion": row[0],
                            "bodega": row[1],
                            "detalle": row[2],
                            "nombre": f"{row[1]} - {row[2]}" if row[2] else row[1],
                            "activo": row[3],
                        }
                    )
        except Exception:
            ubicaciones = []

        return JsonResponse({"ubicaciones": ubicaciones, "total": len(ubicaciones)}, status=200)

    if request.method == "POST":
        if "C" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        bodega = sanitize_text_input(
            str(data.get("bodega", data.get("nombre", ""))).strip()
        )
        detalle = sanitize_text_input(
            str(data.get("detalle", data.get("descripcion", ""))).strip()
        )

        if not bodega and not detalle:
            return JsonResponse(
                {"error": "Debes indicar bodega o detalle para la ubicación."}, status=400
            )
        if not bodega:
            bodega = "Bodega Principal"

        id_ubicacion_bd = None
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO ubicacion (bodega, detalle, activo)
                    VALUES (%s, %s, TRUE)
                    RETURNING id_ubicacion;
                    """,
                    [bodega[:100], detalle[:150]],
                )
                id_ubicacion_bd = int(cursor.fetchone()[0])
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al guardar ubicación en BD: {exc}"}, status=500
            )

        nueva_ubicacion = {
            "id": id_ubicacion_bd,
            "id_ubicacion": id_ubicacion_bd,
            "bodega": bodega,
            "detalle": detalle,
            "nombre": f"{bodega} - {detalle}" if detalle else bodega,
            "activo": True,
        }
        return JsonResponse(
            {"ubicacion": nueva_ubicacion, "mensaje": "Ubicación creada correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_mermas(request: Any) -> JsonResponse:
    """GET/POST /api/v1/mermas/ -> lista o registra mermas en bodega."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        role_perms = RBAC_MATRIX.get(role, {})
        if "R" not in role_perms.get("inventario_bodega", set()) and "R" not in role_perms.get(
            "obras_mantencion", set()
        ):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (R)."},
                status=403,
            )

        q = sanitize_text_input(str(request.GET.get("q", "")).strip()).lower()
        motivo_filtro = sanitize_text_input(str(request.GET.get("motivo", "")).strip()).lower()
        mermas = listar_mermas_sql()

        if motivo_filtro and motivo_filtro not in ("todos", "todos los motivos"):
            mermas = [
                m for m in mermas if motivo_filtro in str(m.get("motivo", "")).lower()
            ]
        if q:
            mermas = [
                m
                for m in mermas
                if any(
                    q in str(m.get(campo, "")).lower()
                    for campo in ("id", "articulo", "responsable", "motivo", "justificacion")
                )
            ]

        return JsonResponse({"mermas": mermas, "total": len(mermas)}, status=200)

    if request.method == "POST":
        role_perms = RBAC_MATRIX.get(role, {})
        if "C" not in role_perms.get("inventario_bodega", set()) and "C" not in role_perms.get(
            "obras_mantencion", set()
        ):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        id_articulo_raw = data.get("id_articulo")
        id_articulo = None
        if id_articulo_raw not in (None, ""):
            try:
                id_articulo = int(id_articulo_raw)
            except (TypeError, ValueError):
                id_articulo = None

        articulo_nombre = sanitize_text_input(
            str(
                data.get("articulo")
                or data.get("nombre_articulo")
                or data.get("nombre")
                or data.get("sku")
                or ""
            ).strip()
        )
        motivo = sanitize_text_input(
            str(data.get("motivo", "Defecto de fábrica")).strip()
        )
        justificacion = sanitize_text_input(
            str(data.get("justificacion", data.get("observacion", ""))).strip()
        )
        fecha_str = sanitize_text_input(
            str(data.get("fecha", data.get("fecha_hora", ""))).strip()
        )

        try:
            cantidad = int(data.get("cantidad", 0))
        except (TypeError, ValueError):
            return JsonResponse({"error": "cantidad debe ser un entero válido."}, status=400)

        if cantidad <= 0:
            return JsonResponse(
                {"error": "La cantidad afectada debe ser mayor a 0."}, status=400
            )

        jwt_payload = getattr(request, "jwt_payload", {}) or {}
        usuario_ref = sanitize_text_input(
            str(
                data.get("usuario")
                or jwt_payload.get("usuario")
                or jwt_payload.get("sub")
                or jwt_payload.get("email")
                or ""
            ).strip()
        )
        id_usr = _resolver_id_usuario_despacho(request) or 1

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                nueva_merma = _registrar_merma_sql(
                    id_articulo=id_articulo,
                    articulo_nombre=articulo_nombre,
                    cantidad=cantidad,
                    motivo=motivo,
                    justificacion=justificacion,
                    fecha_str=fecha_str or None,
                    usuario_ref=usuario_ref or None,
                    descontar_stock=True,
                )
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error PostgreSQL al registrar merma: {exc}"}, status=500
            )

        return JsonResponse(
            {"merma": nueva_merma, "mensaje": "Merma registrada correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_proveedores(request: Any) -> JsonResponse:
    """GET/POST /api/v1/proveedores/ -> lista o registra proveedores."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        role_perms = RBAC_MATRIX.get(role, {})
        if "R" not in role_perms.get("inventario_bodega", set()) and "R" not in role_perms.get(
            "finanzas_costos", set()
        ):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (R)."},
                status=403,
            )

        q = sanitize_text_input(str(request.GET.get("q", "")).strip()).lower()
        proveedores: list[dict[str, Any]] = []

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        id_proveedor,
                        razon_social,
                        rut,
                        correo_electronico,
                        telefono,
                        direccion,
                        activo
                    FROM proveedor
                    ORDER BY id_proveedor ASC;
                    """
                )
                for row in cursor.fetchall():
                    activo_bool = bool(row[6]) if row[6] is not None else True
                    item = {
                        "id": row[0],
                        "id_proveedor": row[0],
                        "razon_social": row[1] or "",
                        "rut": row[2] or "",
                        "correo_electronico": row[3] or "",
                        "correo": row[3] or "",
                        "email": row[3] or "",
                        "telefono": row[4] or "",
                        "direccion": row[5] or "",
                        "activo": activo_bool,
                        "estado": "Activo" if activo_bool else "Inactivo",
                    }
                    if not q or any(
                        q in str(item[campo]).lower()
                        for campo in (
                            "razon_social",
                            "rut",
                            "correo_electronico",
                            "telefono",
                            "direccion",
                        )
                    ):
                        proveedores.append(item)
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al consultar proveedores en BD: {exc}"}, status=400
            )

        return JsonResponse(
            {"proveedores": proveedores, "total": len(proveedores)}, status=200
        )

    if request.method == "POST":
        role_perms = RBAC_MATRIX.get(role, {})
        if "C" not in role_perms.get("inventario_bodega", set()) and "C" not in role_perms.get(
            "finanzas_costos", set()
        ):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        razon_social = sanitize_text_input(str(data.get("razon_social", "")).strip())
        rut = sanitize_text_input(str(data.get("rut", "")).strip())
        correo = sanitize_text_input(
            str(
                data.get("correo_electronico", data.get("correo", data.get("email", "")))
            ).strip()
        )
        telefono = sanitize_text_input(str(data.get("telefono", "")).strip())
        direccion = sanitize_text_input(str(data.get("direccion", "")).strip())

        if not razon_social or not rut:
            return JsonResponse(
                {"error": "Razón social y RUT son obligatorios."}, status=400
            )

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO proveedor (
                        razon_social, rut, correo_electronico, telefono, direccion, activo
                    )
                    VALUES (%s, %s, %s, %s, %s, TRUE)
                    RETURNING id_proveedor;
                    """,
                    [
                        razon_social[:150],
                        rut[:12],
                        correo[:100],
                        telefono[:9],
                        direccion[:200],
                    ],
                )
                id_proveedor_bd = int(cursor.fetchone()[0])
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al registrar proveedor en BD: {exc}"}, status=400
            )

        nuevo_proveedor = {
            "id": id_proveedor_bd,
            "id_proveedor": id_proveedor_bd,
            "razon_social": razon_social,
            "rut": rut,
            "correo_electronico": correo,
            "correo": correo,
            "telefono": telefono,
            "direccion": direccion,
            "activo": True,
            "estado": "Activo",
        }
        return JsonResponse(
            {"proveedor": nuevo_proveedor, "mensaje": "Proveedor registrado correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_proveedor_detalle(request: Any, id_proveedor: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/proveedores/<id_proveedor>/ -> edita o desactiva con justificación previa autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    permiso_requerido = "D" if request.method == "DELETE" else "U"
    role_perms = RBAC_MATRIX.get(role, {})
    if permiso_requerido not in role_perms.get("inventario_bodega", set()) and permiso_requerido not in role_perms.get(
        "finanzas_costos", set()
    ):
        return JsonResponse(
            {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' ({permiso_requerido})."},
            status=403,
        )

    try:
        raw_data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        raw_data = {}

    justificacion = _extraer_justificacion(raw_data)
    if not justificacion or len(justificacion) < 5:
        return JsonResponse(
            {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
            status=400,
        )

    cols_prov = _columnas_tabla_pg("proveedor")
    pk_col = "id_proveedor" if "id_proveedor" in cols_prov else "id"
    es_eliminar = request.method == "DELETE"
    accion_req = "ELIMINACION" if es_eliminar else "MODIFICACION"
    data: dict[str, Any] = {"activo": False} if es_eliminar else raw_data

    cambios_limpios: dict[str, Any] = {}
    limites = {"razon_social": 150, "rut": 12, "telefono": 9, "direccion": 200}
    for campo, max_len in limites.items():
        if campo in data and campo in cols_prov:
            cambios_limpios[campo] = sanitize_text_input(str(data[campo] or "").strip())[:max_len]

    if "activo" in data and "activo" in cols_prov:
        cambios_limpios["activo"] = bool(data["activo"])

    correo_raw = data.get("correo_electronico", data.get("correo", data.get("email")))
    if correo_raw is not None:
        correo_limpio = sanitize_text_input(str(correo_raw or "").strip())[:100]
        if "correo_electronico" in cols_prov:
            cambios_limpios["correo_electronico"] = correo_limpio
        elif "correo" in cols_prov:
            cambios_limpios["correo"] = correo_limpio

    if not cambios_limpios:
        return JsonResponse({"error": "No hay campos válidos para actualizar."}, status=400)

    return _encolar_autorizacion_supabase(
        request=request,
        tabla_afectada="proveedor",
        pk_col=pk_col,
        id_registro=id_proveedor,
        accion=accion_req,
        justificacion=justificacion,
        datos_propuestos=cambios_limpios,
        etiqueta_registro=cambios_limpios.get("razon_social", f"Proveedor #{id_proveedor}"),
    )


@csrf_exempt
def api_clientes(request: Any) -> JsonResponse:
    """GET/POST /api/v1/clientes/ -> lista o registra clientes."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        role_perms = RBAC_MATRIX.get(role, {})
        modulo_ok = (
            "R" in role_perms.get("obras_mantencion", set())
            or "R" in role_perms.get("inventario_bodega", set())
            or "R" in role_perms.get("finanzas_costos", set())
        )
        if not modulo_ok:
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en clientes (R)."},
                status=403,
            )

        q = sanitize_text_input(str(request.GET.get("q", "")).strip()).lower()
        clientes: list[dict[str, Any]] = []

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        id_cliente,
                        nombres,
                        apellidos,
                        rut,
                        correo_electronico,
                        telefono,
                        direccion,
                        activo
                    FROM cliente
                    ORDER BY id_cliente ASC;
                    """
                )
                for row in cursor.fetchall():
                    nombres_val = row[1] or ""
                    apellidos_val = row[2] or ""
                    nombre_completo = f"{nombres_val} {apellidos_val}".strip()
                    activo_bool = bool(row[7]) if row[7] is not None else True
                    item = {
                        "id": row[0],
                        "id_cliente": row[0],
                        "nombres": nombres_val,
                        "apellidos": apellidos_val,
                        "nombre_razon_social": nombre_completo,
                        "razon_social": nombre_completo,
                        "nombre": nombre_completo,
                        "rut": row[3] or "",
                        "correo_electronico": row[4] or "",
                        "correo": row[4] or "",
                        "email": row[4] or "",
                        "telefono": row[5] or "",
                        "direccion": row[6] or "",
                        "activo": activo_bool,
                        "estado": "Activo" if activo_bool else "Inactivo",
                    }
                    if not q or any(
                        q in str(item[campo]).lower()
                        for campo in (
                            "nombres",
                            "apellidos",
                            "nombre_razon_social",
                            "rut",
                            "correo_electronico",
                            "telefono",
                            "direccion",
                        )
                    ):
                        clientes.append(item)
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al consultar clientes en BD: {exc}"}, status=500
            )

        return JsonResponse(
            {"clientes": clientes, "total": len(clientes)}, status=200
        )

    if request.method == "POST":
        role_perms = RBAC_MATRIX.get(role, {})
        modulo_ok = (
            "C" in role_perms.get("obras_mantencion", set())
            or "C" in role_perms.get("inventario_bodega", set())
            or "C" in role_perms.get("finanzas_costos", set())
        )
        if not modulo_ok:
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en clientes (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        nombres_raw = sanitize_text_input(
            str(
                data.get(
                    "nombres",
                    data.get(
                        "nombre_razon_social",
                        data.get("razon_social", data.get("nombre", "")),
                    ),
                )
            ).strip()
        )
        apellidos_raw = sanitize_text_input(str(data.get("apellidos", "")).strip())

        if not apellidos_raw and " " in nombres_raw:
            partes = nombres_raw.split(" ", 1)
            nombres = partes[0].strip()
            apellidos = partes[1].strip()
        else:
            nombres = nombres_raw
            apellidos = apellidos_raw or "-"

        rut = sanitize_text_input(str(data.get("rut", "")).strip())
        correo = sanitize_text_input(
            str(
                data.get("correo_electronico", data.get("correo", data.get("email", "")))
            ).strip()
        )
        telefono = sanitize_text_input(str(data.get("telefono", "")).strip())
        direccion = sanitize_text_input(str(data.get("direccion", "")).strip())

        if not nombres or not rut:
            return JsonResponse(
                {"error": "Nombre/Razón social y RUT son obligatorios."}, status=400
            )

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO cliente (
                        nombres, apellidos, rut, correo_electronico, telefono, direccion, activo
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                    RETURNING id_cliente;
                    """,
                    [
                        nombres[:100],
                        apellidos[:100],
                        rut[:12],
                        correo[:100],
                        telefono[:9],
                        direccion[:200],
                    ],
                )
                id_cliente_bd = int(cursor.fetchone()[0])
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al guardar cliente en BD: {exc}"}, status=500
            )

        nombre_completo = f"{nombres} {apellidos}".strip()
        nuevo_cliente = {
            "id": id_cliente_bd,
            "id_cliente": id_cliente_bd,
            "nombres": nombres,
            "apellidos": apellidos,
            "nombre_razon_social": nombre_completo,
            "razon_social": nombre_completo,
            "nombre": nombre_completo,
            "rut": rut,
            "correo_electronico": correo,
            "correo": correo,
            "telefono": telefono,
            "direccion": direccion,
            "activo": True,
            "estado": "Activo",
        }
        return JsonResponse(
            {"cliente": nuevo_cliente, "mensaje": "Cliente registrado correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_cliente_detalle(request: Any, id_cliente: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/clientes/<id_cliente>/ -> edita o desactiva con justificación previa autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    permiso_requerido = "D" if request.method == "DELETE" else "U"
    role_perms = RBAC_MATRIX.get(role, {})
    if (
        permiso_requerido not in role_perms.get("obras_mantencion", set())
        and permiso_requerido not in role_perms.get("inventario_bodega", set())
        and permiso_requerido not in role_perms.get("finanzas_costos", set())
    ):
        return JsonResponse(
            {"error": f"Acceso denegado para rol '{role}' en clientes ({permiso_requerido})."},
            status=403,
        )

    try:
        raw_data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        raw_data = {}

    justificacion = _extraer_justificacion(raw_data)
    if not justificacion or len(justificacion) < 5:
        return JsonResponse(
            {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
            status=400,
        )

    cols_cli = _columnas_tabla_pg("cliente")
    pk_col = "id_cliente" if "id_cliente" in cols_cli else "id"
    es_eliminar = request.method == "DELETE"
    accion_req = "ELIMINACION" if es_eliminar else "MODIFICACION"
    data: dict[str, Any] = {"activo": False} if es_eliminar else raw_data

    cambios_limpios: dict[str, Any] = {}
    if "nombres" in data or "apellidos" in data:
        if "nombres" in data and "nombres" in cols_cli:
            cambios_limpios["nombres"] = sanitize_text_input(str(data["nombres"] or "").strip())[:100]
        if "apellidos" in data and "apellidos" in cols_cli:
            cambios_limpios["apellidos"] = sanitize_text_input(str(data["apellidos"] or "").strip())[:100]
    else:
        nombre_full = data.get("nombre_razon_social", data.get("razon_social", data.get("nombre")))
        if nombre_full is not None:
            nombre_limpio = sanitize_text_input(str(nombre_full or "").strip())
            if "nombres" in cols_cli and "apellidos" in cols_cli:
                nom_p, ape_p = nombre_limpio.split(" ", 1) if " " in nombre_limpio else (nombre_limpio, "-")
                cambios_limpios["nombres"] = nom_p.strip()[:100]
                cambios_limpios["apellidos"] = ape_p.strip()[:100]

    limites = {"rut": 12, "telefono": 9, "direccion": 200}
    for campo, max_len in limites.items():
        if campo in data and campo in cols_cli:
            cambios_limpios[campo] = sanitize_text_input(str(data[campo] or "").strip())[:max_len]

    if "activo" in data and "activo" in cols_cli:
        cambios_limpios["activo"] = bool(data["activo"])

    correo_raw = data.get("correo_electronico", data.get("correo", data.get("email")))
    if correo_raw is not None:
        correo_limpio = sanitize_text_input(str(correo_raw or "").strip())[:100]
        if "correo_electronico" in cols_cli:
            cambios_limpios["correo_electronico"] = correo_limpio
        elif "correo" in cols_cli:
            cambios_limpios["correo"] = correo_limpio

    if not cambios_limpios:
        return JsonResponse({"error": "No hay campos válidos para actualizar."}, status=400)

    etiqueta = f"{cambios_limpios.get('nombres', '')} {cambios_limpios.get('apellidos', '')}".strip()
    return _encolar_autorizacion_supabase(
        request=request,
        tabla_afectada="cliente",
        pk_col=pk_col,
        id_registro=id_cliente,
        accion=accion_req,
        justificacion=justificacion,
        datos_propuestos=cambios_limpios,
        etiqueta_registro=etiqueta or f"Cliente #{id_cliente}",
    )


@csrf_exempt
def api_facturas(request: Any) -> JsonResponse:
    """GET/POST /api/v1/facturas/ -> lista o registra facturas de compra."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        if "R" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (R)."},
                status=403,
            )

        q = sanitize_text_input(str(request.GET.get("q", "")).strip()).lower()
        facturas: list[dict[str, Any]] = []

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        f.id_factura,
                        f.numero,
                        f.id_proveedor,
                        p.razon_social,
                        f.id_ubicacion,
                        u.bodega,
                        u.detalle,
                        f.fecha_compra,
                        f.comprobante,
                        f.monto_neto,
                        f.iva,
                        f.monto_bruto,
                        f.id_usuario
                    FROM factura f
                    LEFT JOIN proveedor p ON p.id_proveedor = f.id_proveedor
                    LEFT JOIN ubicacion u ON u.id_ubicacion = f.id_ubicacion
                    ORDER BY f.id_factura DESC;
                    """
                )
                for row in cursor.fetchall():
                    ubicacion_txt = (
                        f"{row[5]} - {row[6]}" if row[5] and row[6] else (row[5] or "")
                    )
                    item = {
                        "id": row[0],
                        "id_factura": row[0],
                        "numero": row[1] or "",
                        "numero_factura": row[1] or "",
                        "id_proveedor": row[2],
                        "proveedor": row[3] or "",
                        "id_ubicacion": row[4],
                        "ubicacion": ubicacion_txt,
                        "fecha_compra": str(row[7]) if row[7] is not None else "",
                        "comprobante": row[8] or "",
                        "monto_neto": float(row[9] or 0),
                        "iva": float(row[10] or 0),
                        "monto_bruto": float(row[11] or 0),
                        "id_usuario": row[12],
                    }
                    if not q or any(
                        q in str(item[campo]).lower()
                        for campo in (
                            "id_factura",
                            "numero",
                            "proveedor",
                            "ubicacion",
                            "fecha_compra",
                        )
                    ):
                        facturas.append(item)
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al consultar facturas en BD: {exc}"}, status=500
            )

        return JsonResponse({"facturas": facturas, "total": len(facturas)}, status=200)

    if request.method == "POST":
        if "C" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        numero = sanitize_text_input(
            str(data.get("numero", data.get("numero_factura", data.get("nro_factura", "")))).strip()
        )
        fecha_compra = sanitize_text_input(
            str(data.get("fecha_compra", data.get("fecha", ""))).strip()
        )
        comprobante = sanitize_text_input(
            str(data.get("comprobante", "")).strip()
        )

        try:
            id_proveedor = int(data.get("id_proveedor") or data.get("proveedor_id"))
            id_ubicacion = int(data.get("id_ubicacion") or data.get("ubicacion_id"))
            monto_neto = float(data.get("monto_neto", 0))
        except (TypeError, ValueError):
            return JsonResponse(
                {"error": "id_proveedor, id_ubicacion y monto_neto deben ser válidos."},
                status=400,
            )

        if not numero:
            return JsonResponse(
                {"error": "El número de factura es obligatorio."}, status=400
            )

        iva_raw = data.get("iva")
        bruto_raw = data.get("monto_bruto")
        iva = float(iva_raw) if iva_raw is not None else round(monto_neto * 0.19, 2)
        monto_bruto = float(bruto_raw) if bruto_raw is not None else round(monto_neto + iva, 2)

        jwt_payload = getattr(request, "jwt_payload", {}) or {}
        id_usuario = None
        for clave_u in ("id_usuario", "user_id", "sub"):
            val_u = data.get(clave_u) if data.get(clave_u) is not None else jwt_payload.get(clave_u)
            if val_u is not None:
                try:
                    id_usuario = int(val_u)
                    break
                except (TypeError, ValueError):
                    pass

        if id_usuario is None:
            user_obj = getattr(request, "user", None)
            if getattr(user_obj, "is_authenticated", False) and getattr(user_obj, "pk", None):
                try:
                    id_usuario = int(user_obj.pk)
                except (TypeError, ValueError):
                    id_usuario = None

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    if id_usuario is None:
                        cursor.execute(
                            "SELECT id_usuario FROM usuario WHERE activo = TRUE ORDER BY id_usuario ASC LIMIT 1;"
                        )
                        row_usr = cursor.fetchone()
                        if row_usr and row_usr[0] is not None:
                            id_usuario = int(row_usr[0])

                    if id_usuario is None:
                        return JsonResponse(
                            {"error": "No se pudo determinar un id_usuario válido para la factura."},
                            status=400,
                        )

                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usuario)])

                    cursor.execute(
                        """
                        INSERT INTO factura (
                            id_proveedor,
                            id_usuario,
                            id_ubicacion,
                            numero,
                            fecha_compra,
                            comprobante,
                            monto_neto,
                            iva,
                            monto_bruto
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id_factura;
                        """,
                        [
                            id_proveedor,
                            id_usuario,
                            id_ubicacion,
                            numero[:30],
                            fecha_compra or None,
                            comprobante[:255] or None,
                            monto_neto,
                            iva,
                            monto_bruto,
                        ],
                    )
                    id_factura_bd = int(cursor.fetchone()[0])

                    detalles = data.get("detalles") or data.get("items") or []
                    if isinstance(detalles, list):
                        for det in detalles:
                            if not isinstance(det, dict):
                                continue
                            try:
                                id_art = int(det.get("id_articulo") or det.get("articulo_id"))
                                cant = int(det.get("cantidad", 0))
                                p_unit = float(det.get("precio_unitario", det.get("precio", 0)))
                            except (TypeError, ValueError):
                                continue
                            if cant > 0:
                                cursor.execute(
                                    """
                                    INSERT INTO detalle_factura (
                                        id_factura,
                                        id_articulo,
                                        cantidad,
                                        precio_unitario
                                    )
                                    VALUES (%s, %s, %s, %s)
                                    RETURNING id_detalle;
                                    """,
                                    [id_factura_bd, id_art, cant, p_unit],
                                )
                                row_df = cursor.fetchone()
                                id_detalle_fac_bd = (
                                    int(row_df[0]) if row_df and row_df[0] is not None else None
                                )

                                cursor.execute(
                                    "SELECT stock_actual, precio FROM articulo WHERE id_articulo = %s FOR UPDATE;",
                                    [id_art],
                                )
                                row_art_f = cursor.fetchone()
                                if row_art_f:
                                    stock_actual_f = int(row_art_f[0] or 0)
                                    costo_f = float(
                                        p_unit if p_unit > 0 else (row_art_f[1] or 0.0)
                                    )
                                    nuevo_stock_f = stock_actual_f + cant
                                    nuevo_estado_f = (
                                        "sin stock" if nuevo_stock_f <= 0 else "en bodega"
                                    )
                                    cursor.execute(
                                        "UPDATE articulo SET stock_actual = %s, estado = %s WHERE id_articulo = %s;",
                                        [nuevo_stock_f, nuevo_estado_f, id_art],
                                    )
                                    _registrar_cardex_sql(
                                        id_articulo=id_art,
                                        id_usuario=id_usuario,
                                        tipo_sql="ingreso",
                                        cantidad=cant,
                                        stock_resultante=nuevo_stock_f,
                                        costo_unitario=costo_f,
                                        id_detalle_factura=id_detalle_fac_bd,
                                    )
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al guardar factura en BD: {exc}"}, status=500
            )

        nueva_factura = {
            "id": id_factura_bd,
            "id_factura": id_factura_bd,
            "numero": numero,
            "numero_factura": numero,
            "id_proveedor": id_proveedor,
            "id_ubicacion": id_ubicacion,
            "fecha_compra": fecha_compra,
            "comprobante": comprobante,
            "monto_neto": monto_neto,
            "iva": iva,
            "monto_bruto": monto_bruto,
            "id_usuario": id_usuario,
        }
        return JsonResponse(
            {"factura": nueva_factura, "mensaje": "Factura registrada correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_reporte_financiero(request: Any) -> JsonResponse:
    """GET /api/v1/reporte-financiero/ -> balance de ingresos y egresos de inventario."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method != "GET":
        return JsonResponse({"error": "Método no permitido."}, status=405)

    if "R" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
        return JsonResponse(
            {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (R)."},
            status=403,
        )

    q = sanitize_text_input(str(request.GET.get("q", "")).strip()).lower()
    tipo_filtro = sanitize_text_input(str(request.GET.get("tipo", "")).strip()).upper()
    movimientos: list[dict[str, Any]] = []
    ingresos_totales = 0.0
    egresos_totales = 0.0

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    f.id_factura,
                    f.numero,
                    f.fecha_compra,
                    COALESCE(p.razon_social, 'Proveedor') AS entidad,
                    COALESCE(f.monto_neto, 0),
                    COALESCE(f.iva, 0),
                    COALESCE(f.monto_bruto, 0)
                FROM factura f
                LEFT JOIN proveedor p ON p.id_proveedor = f.id_proveedor
                ORDER BY f.id_factura DESC;
                """
            )
            for row in cursor.fetchall():
                neto = float(row[4] or 0)
                iva = float(row[5] or 0)
                bruto = float(row[6] or (neto + iva))
                egresos_totales += bruto
                mov = {
                    "id": f"FAC-{row[0]}",
                    "doc": row[1] or f"FAC-{row[0]}",
                    "fecha": str(row[2]) if row[2] is not None else "",
                    "concepto": row[3] or "Compra / Factura",
                    "tipo": "EGRESO",
                    "monto_neto": neto,
                    "iva": iva,
                    "total_bruto": bruto,
                }
                if tipo_filtro in ("INGRESO", "EGRESO") and mov["tipo"] != tipo_filtro:
                    continue
                if not q or any(
                    q in str(mov[k]).lower()
                    for k in ("id", "doc", "fecha", "concepto", "tipo")
                ):
                    movimientos.append(mov)
    except Exception as exc:
        return JsonResponse(
            {"error": f"Error al generar reporte financiero: {exc}"}, status=500
        )

    balance_neto = round(ingresos_totales - egresos_totales, 2)
    return JsonResponse(
        {
            "ingresos_totales": round(ingresos_totales, 2),
            "egresos_totales": round(egresos_totales, 2),
            "balance_neto": balance_neto,
            "movimientos": movimientos,
            "total": len(movimientos),
        },
        status=200,
    )

@csrf_exempt
@require_rbac("autorizaciones", "R")
def api_autorizaciones(request: Any) -> JsonResponse:
    """GET/POST /api/v1/autorizaciones/ -> lista o resuelve solicitudes de autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        if "R" not in RBAC_MATRIX.get(role, {}).get("autorizaciones", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en 'autorizaciones' (R)."},
                status=403,
            )

        estado_filtro = sanitize_text_input(request.GET.get("estado", "")).strip().lower()
        q = sanitize_text_input(request.GET.get("q", "")).strip().lower()
        where_sql = ""
        params: list[Any] = []
        if estado_filtro in ("pendiente", "aprobada", "rechazada"):
            where_sql = "WHERE LOWER(a.estado::text) = %s"
            params.append(estado_filtro)

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT
                        a.id_autorizacion,
                        a.id_movimiento,
                        a.id_solicitante,
                        COALESCE(NULLIF(TRIM(CONCAT(u.nombres, ' ', u.apellidos)), ''), u.usuario, 'Usuario #' || a.id_solicitante) AS solicitante,
                        a.id_autorizador,
                        a.tabla_afectada,
                        a.accion::text,
                        a.motivo,
                        a.justificacion,
                        a.datos_propuestos,
                        a.estado::text,
                        a.ejecutada,
                        a.fecha_solicitud,
                        a.fecha_resolucion
                    FROM autorizacion a
                    LEFT JOIN usuario u ON u.id_usuario = a.id_solicitante
                    {where_sql}
                    ORDER BY
                        CASE WHEN LOWER(a.estado::text) = 'pendiente' THEN 0 ELSE 1 END,
                        a.id_autorizacion DESC;
                    """,
                    params,
                )
                filas = cursor.fetchall()

            resultados = []
            for r in filas:
                datos_raw = r[9]
                if isinstance(datos_raw, dict):
                    datos_parsed = datos_raw
                elif isinstance(datos_raw, str) and datos_raw.strip():
                    try:
                        datos_parsed = json.loads(datos_raw)
                    except json.JSONDecodeError:
                        datos_parsed = {}
                else:
                    datos_parsed = {}

                item = {
                    "id_autorizacion": r[0],
                    "id": r[0],
                    "id_movimiento": r[1],
                    "id_solicitante": r[2],
                    "solicitante": r[3],
                    "id_autorizador": r[4],
                    "tabla_afectada": r[5],
                    "modulo": (r[5] or "").upper(),
                    "accion": r[6],
                    "motivo": r[7],
                    "justificacion": r[8],
                    "datos_propuestos": datos_parsed,
                    "estado": r[10],
                    "ejecutada": bool(r[11]),
                    "fecha_solicitud": str(r[12]) if r[12] else None,
                    "fecha_resolucion": str(r[13]) if r[13] else None,
                }
                if not q or any(
                    q in str(item.get(c, "")).lower()
                    for c in ("id", "solicitante", "tabla_afectada", "modulo", "accion", "motivo", "justificacion", "estado")
                ):
                    resultados.append(item)

            return JsonResponse({"autorizaciones": resultados, "total": len(resultados)}, status=200)
        except Exception as exc:
            return JsonResponse({"error": f"Error al listar autorizaciones: {exc}"}, status=500)

    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        id_aut = data.get("id_autorizacion") or data.get("id")
        estado_nuevo = sanitize_text_input(
            str(data.get("estado", data.get("accion", ""))).strip()
        ).lower()

        # 1) Si NO viene id_autorizacion pero sí viene tabla_afectada/modulo + justificacion,
        # el modal está CREANDO una solicitud nueva (ej. desde Obras, Proveedores, Clientes, etc.):
        if not id_aut and (data.get("tabla_afectada") or data.get("modulo")):
            tabla_req = sanitize_text_input(
                str(data.get("tabla_afectada") or data.get("modulo") or "").strip()
            ).lower()
            if tabla_req in ("obras", "gestion_obras", "obras_mantencion"):
                tabla_req = "obra"
            elif tabla_req in ("inventario", "articulos", "inventario_bodega"):
                tabla_req = "articulo"
            elif tabla_req in ("proveedores", "gestion_proveedores", "finanzas_costos"):
                tabla_req = "proveedor"
            elif tabla_req in ("clientes", "gestion_clientes"):
                tabla_req = "cliente"
            elif tabla_req in ("categorias", "gestion_categorias"):
                tabla_req = "categoria"
            elif tabla_req in ("ubicaciones", "bodegas", "gestion_ubicaciones"):
                tabla_req = "ubicacion"
            elif tabla_req in ("usuarios", "gestion_usuarios", "usuarios_roles"):
                tabla_req = "usuario"

            pk_map = {
                "obra": "id_obra",
                "articulo": "id_articulo",
                "proveedor": "id_proveedor",
                "cliente": "id_cliente",
                "categoria": "id_categoria",
                "ubicacion": "id_ubicacion",
                "usuario": "id_usuario",
            }
            pk_col = pk_map.get(tabla_req, f"id_{tabla_req}")
            datos_prop = (
                dict(data["datos_propuestos"])
                if isinstance(data.get("datos_propuestos"), dict)
                else {}
            )
            id_reg = (
                data.get("id_registro")
                or data.get("id_proveedor")
                or data.get("id_obra")
                or data.get("id_articulo")
                or data.get("id_cliente")
                or data.get("id_categoria")
                or data.get("id_ubicacion")
                or data.get("id_usuario")
                or datos_prop.get("id_registro")
                or datos_prop.get(pk_col)
                or datos_prop.get("id")
            )
            just_req = _extraer_justificacion(data)
            acc_req = str(data.get("accion") or data.get("tipo_accion") or "modificar")

            if _normalizar_accion_enum(acc_req) == "eliminar" and not datos_prop:
                datos_prop = {"activo": False}

            if not id_reg:
                return JsonResponse(
                    {"error": "Falta el identificador del registro a modificar/eliminar."},
                    status=400,
                )

            etiqueta_default = (
                data.get("etiqueta")
                or datos_prop.get("razon_social")
                or datos_prop.get("nombre")
                or datos_prop.get("bodega")
                or f"{tabla_req.capitalize()} #{id_reg}"
            )

            return _encolar_autorizacion_supabase(
                request=request,
                tabla_afectada=tabla_req,
                pk_col=pk_col,
                id_registro=int(id_reg),
                accion=acc_req,
                justificacion=just_req,
                datos_propuestos=datos_prop,
                etiqueta_registro=str(etiqueta_default),
            )

        # 2) Flujo de aprobación/rechazo (solo ADMIN_TI):
        if role != "ADMIN_TI":
            return JsonResponse(
                {"error": "Solo el Administrador (ADMIN_TI) puede validar solicitudes."},
                status=403,
            )

        if not id_aut or estado_nuevo not in ("aprobada", "rechazada"):
            return JsonResponse(
                {"error": "Indique id_autorizacion y estado ('aprobada' o 'rechazada')."},
                status=400,
            )

        id_admin = _resolver_id_usuario_despacho(request)
        if not id_admin:
            return JsonResponse(
                {"error": "No se pudo identificar al administrador autenticado."},
                status=401,
            )

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT id_solicitante, tabla_afectada, accion::text, datos_propuestos, estado::text
                        FROM autorizacion
                        WHERE id_autorizacion = %s
                        FOR UPDATE;
                        """,
                        [int(id_aut)],
                    )
                    fila = cursor.fetchone()
                    if not fila:
                        return JsonResponse({"error": "Solicitud no encontrada."}, status=404)

                    id_solicitante, tabla_afectada, accion_aut, raw_datos, estado_actual = fila
                    if str(estado_actual).lower() != "pendiente":
                        return JsonResponse(
                            {"error": f"La solicitud ya fue resuelta ({estado_actual})."},
                            status=409,
                        )

                    # Bloquear autoaprobación / autorrechazo
                    if id_solicitante is not None and int(id_admin) == int(id_solicitante):
                        return JsonResponse(
                            {
                                "error": (
                                    "No puedes aprobar ni rechazar tu propia solicitud. "
                                    "Debe validarla otro Administrador."
                                )
                            },
                            status=403,
                        )

                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_admin)])

                    ejecutada_flag = False
                    if estado_nuevo == "aprobada":
                        # 1) Resuelve la solicitud sin marcar ejecutada=TRUE todavía
                        cursor.execute(
                            """
                            UPDATE autorizacion
                            SET estado = 'aprobada',
                                id_autorizador = %s,
                                fecha_resolucion = CURRENT_DATE
                            WHERE id_autorizacion = %s;
                            """,
                            [int(id_admin), int(id_aut)],
                        )

                        if isinstance(raw_datos, dict):
                            datos_dict = raw_datos
                        elif isinstance(raw_datos, str) and raw_datos.strip():
                            datos_dict = json.loads(raw_datos)
                        else:
                            datos_dict = {}

                        _ejecutar_cambio_autorizado(cursor, tabla_afectada, accion_aut, datos_dict)

                        # 2) Marca ejecutada = TRUE una vez aplicado el cambio
                        cursor.execute(
                            """
                            UPDATE autorizacion
                            SET ejecutada = TRUE
                            WHERE id_autorizacion = %s;
                            """,
                            [int(id_aut)],
                        )
                        ejecutada_flag = True
                    else:
                        # Rechazada: mantiene ejecutada = FALSE y fecha_resolucion = NULL
                        cursor.execute(
                            """
                            UPDATE autorizacion
                            SET estado = 'rechazada',
                                id_autorizador = %s,
                                ejecutada = FALSE,
                                fecha_resolucion = NULL
                            WHERE id_autorizacion = %s;
                            """,
                            [int(id_admin), int(id_aut)],
                        )

            return JsonResponse(
                {
                    "id_autorizacion": int(id_aut),
                    "estado": estado_nuevo,
                    "ejecutada": ejecutada_flag,
                    "id_autorizador": int(id_admin),
                    "mensaje": f"Solicitud {estado_nuevo} y reflejada en Supabase.",
                },
                status=200,
            )
        except Exception as exc:
            return JsonResponse({"error": f"Error al procesar autorización: {exc}"}, status=500)

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
@require_rbac("inventario_bodega", "C")
def api_orquestar_movimiento(request: Any) -> JsonResponse:
    """POST /api/v1/movimientos/orquestar/ -> actualiza stock, cardex y telemetría."""
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    sku = sanitize_text_input(
        str(data.get("sku", data.get("id_articulo", ""))).strip()
    )
    tipo = sanitize_text_input(str(data.get("tipo", "")).strip()).upper()
    telemetria = data.get("telemetria") or {"temperatura_c": 4.2, "origen": "API_REST"}
    if isinstance(telemetria, dict):
        if data.get("motivo") and "motivo" not in telemetria:
            telemetria["motivo"] = sanitize_text_input(str(data.get("motivo")).strip())
        if data.get("justificacion") and "justificacion" not in telemetria:
            telemetria["justificacion"] = sanitize_text_input(
                str(data.get("justificacion")).strip()
            )
    usuario = sanitize_text_input(str(data.get("usuario", "operador@fyag.cl")).strip())

    try:
        cantidad = int(data.get("cantidad", 0))
        precio_neto = int(data.get("precio_neto", 0))
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "cantidad y precio_neto deben ser enteros."}, status=400
        )

    if (
        not sku
        or tipo not in ("INGRESO", "EGRESO", "SALIDA", "MERMA", "AJUSTE")
        or cantidad <= 0
        or precio_neto < 0
    ):
        return JsonResponse({"error": "Parámetros de movimiento inválidos."}, status=400)

    resultado = orquestar_movimiento_bodega(
        sku, tipo, cantidad, precio_neto, usuario, telemetria
    )
    status_code = resultado.pop("status", 200)
    return JsonResponse(resultado, status=status_code)


@csrf_exempt
@require_rbac("inventario_bodega", "C")
def api_sincronizar_offline(request: Any) -> JsonResponse:
    """POST /api/v1/sync/batch/ -> sincroniza caché local tras caída de red."""
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    operaciones = data.get("operaciones", [])
    if not isinstance(operaciones, list):
        return JsonResponse(
            {"error": "El campo 'operaciones' debe ser una lista."}, status=400
        )

    usuario = sanitize_text_input(str(data.get("usuario", "movil@fyag.cl")).strip())
    resumen = sincronizar_lote_offline(operaciones, usuario)
    return JsonResponse(
        {"mensaje": "Sincronización batch completada.", "resumen": resumen}, status=207
    )


@csrf_exempt
def api_articulo_detalle(request: Any, id_articulo: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/inventario/items/<id_articulo>/ -> actualiza o elimina con justificación."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    permiso_requerido = "D" if request.method == "DELETE" else "U"
    if permiso_requerido not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
        return JsonResponse(
            {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' ({permiso_requerido})."},
            status=403,
        )

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        data = {}

    justificacion = _extraer_justificacion(data)
    if not justificacion or len(justificacion) < 5:
        return JsonResponse(
            {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
            status=400,
        )

    cols_art = _columnas_tabla_pg("articulo")
    pk_col = "id_articulo" if "id_articulo" in cols_art else "id"
    id_usr = _resolver_id_usuario_despacho(request) or 1

    if request.method == "DELETE":
        if justificacion:
            return _encolar_autorizacion_supabase(
                request=request,
                tabla_afectada="articulo",
                pk_col=pk_col,
                id_registro=id_articulo,
                accion="eliminar",
                justificacion=justificacion,
                datos_propuestos={"activo": False},
                etiqueta_registro=f"Artículo #{id_articulo}",
            )

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                    cursor.execute(f"SELECT {pk_col} FROM articulo WHERE {pk_col} = %s;", [id_articulo])
                    if cursor.fetchone() is None:
                        return JsonResponse({"error": "Artículo no encontrado."}, status=404)
                    if "activo" in cols_art:
                        cursor.execute(f"UPDATE articulo SET activo = FALSE WHERE {pk_col} = %s;", [id_articulo])
                    else:
                        cursor.execute(f"DELETE FROM articulo WHERE {pk_col} = %s;", [id_articulo])
            return JsonResponse(
                {
                    "id": id_articulo,
                    "id_articulo": id_articulo,
                    "eliminado": True,
                    "mensaje": "Artículo eliminado en Supabase.",
                },
                status=200,
            )
        except Exception as exc:
            return JsonResponse({"error": f"Error PostgreSQL al eliminar artículo: {exc}"}, status=500)

    candidatos: dict[str, Any] = {}
    if "nombre" in data and "nombre" in cols_art:
        val = sanitize_text_input(str(data["nombre"]).strip())
        if val:
            candidatos["nombre"] = val[:150]

    sku_val = data.get("sku", data.get("codigo_de_barras"))
    if sku_val is not None:
        sku_clean = sanitize_text_input(str(sku_val).strip())
        for col_sku in ("sku", "codigo_de_barras", "codigo"):
            if col_sku in cols_art:
                candidatos[col_sku] = sku_clean[:80]

    stock_val = data.get("stock", data.get("stock_actual"))
    if stock_val is not None:
        try:
            stock_int = int(stock_val)
        except (TypeError, ValueError):
            return JsonResponse({"error": "stock debe ser entero."}, status=400)
        for col_stock in ("stock", "stock_actual"):
            if col_stock in cols_art:
                candidatos[col_stock] = stock_int

    if "stock_critico" in data and "stock_critico" in cols_art:
        try:
            candidatos["stock_critico"] = int(data["stock_critico"])
        except (TypeError, ValueError):
            return JsonResponse({"error": "stock_critico debe ser entero."}, status=400)

    if "precio" in data and "precio" in cols_art:
        try:
            candidatos["precio"] = float(data["precio"])
        except (TypeError, ValueError):
            return JsonResponse({"error": "precio debe ser numérico."}, status=400)

    unidad_val = data.get("unidad_de_medida", data.get("unidad"))
    if unidad_val is not None:
        uni_clean = sanitize_text_input(str(unidad_val).strip())
        for col_uni in ("unidad_de_medida", "unidad"):
            if col_uni in cols_art:
                candidatos[col_uni] = uni_clean[:40]

    cat_id = data.get("id_categoria", data.get("categoria_id"))
    if cat_id not in (None, ""):
        try:
            cat_int = int(cat_id)
            for col_cat in ("id_categoria", "categoria_id"):
                if col_cat in cols_art:
                    candidatos[col_cat] = cat_int
        except (TypeError, ValueError):
            return JsonResponse({"error": "id_categoria debe ser entero."}, status=400)

    ub_id = data.get("id_ubicacion", data.get("ubicacion_id"))
    if ub_id not in (None, ""):
        try:
            ub_int = int(ub_id)
            for col_ub in ("id_ubicacion", "ubicacion_id"):
                if col_ub in cols_art:
                    candidatos[col_ub] = ub_int
        except (TypeError, ValueError):
            return JsonResponse({"error": "id_ubicacion debe ser entero."}, status=400)

    if not candidatos:
        return JsonResponse({"error": "No hay campos válidos para actualizar."}, status=400)

    if justificacion:
        return _encolar_autorizacion_supabase(
            request=request,
            tabla_afectada="articulo",
            pk_col=pk_col,
            id_registro=id_articulo,
            accion="modificar",
            justificacion=justificacion,
            datos_propuestos=candidatos,
            etiqueta_registro=candidatos.get("nombre", f"Artículo #{id_articulo}"),
        )

    set_clauses = [f"{col} = %s" for col in candidatos]
    params = list(candidatos.values()) + [id_articulo]

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                cursor.execute(f"SELECT {pk_col} FROM articulo WHERE {pk_col} = %s;", [id_articulo])
                if cursor.fetchone() is None:
                    return JsonResponse({"error": "Artículo no encontrado."}, status=404)
                cursor.execute(
                    f"UPDATE articulo SET {', '.join(set_clauses)} WHERE {pk_col} = %s;",
                    params,
                )
        return JsonResponse(
            {
                "id": id_articulo,
                "id_articulo": id_articulo,
                "actualizado": True,
                "mensaje": "Artículo actualizado y guardado en Supabase.",
                **candidatos,
            },
            status=200,
        )
    except Exception as exc:
        return JsonResponse({"error": f"Error PostgreSQL al actualizar artículo: {exc}"}, status=500)


@csrf_exempt
def api_categoria_detalle(request: Any, id_categoria: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/categorias/<id_categoria>/ -> edita/desactiva o encola autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    permiso = "D" if request.method == "DELETE" else "U"
    if permiso not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
        return JsonResponse({"error": f"Acceso denegado ({permiso})."}, status=403)

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        data = {}

    justificacion = _extraer_justificacion(data)
    es_eliminar = request.method == "DELETE"
    accion_req = "ELIMINACION" if es_eliminar else "MODIFICACION"
    cambios_limpios: dict[str, Any] = {}

    if es_eliminar:
        cambios_limpios["activo"] = False
    else:
        nombre = sanitize_text_input(
            str(data.get("nombre", data.get("nombre_categoria", ""))).strip()
        )
        if nombre:
            cambios_limpios["nombre"] = nombre[:100]
        if isinstance(data.get("activo"), bool):
            cambios_limpios["activo"] = data["activo"]

    if justificacion or role != "ADMIN_TI":
        if not justificacion or len(justificacion) < 5:
            return JsonResponse(
                {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
                status=400,
            )
        return _encolar_autorizacion_supabase(
            request=request,
            tabla_afectada="categoria",
            pk_col="id_categoria",
            id_registro=id_categoria,
            accion=accion_req,
            justificacion=justificacion,
            datos_propuestos=cambios_limpios,
            etiqueta_registro=cambios_limpios.get("nombre", f"ID #{id_categoria}"),
        )

    if not cambios_limpios:
        return JsonResponse({"error": "No hay campos válidos para actualizar."}, status=400)

    id_usr = _resolver_id_usuario_despacho(request) or 1
    sets = [f"{col} = %s" for col in cambios_limpios]
    params = list(cambios_limpios.values()) + [id_categoria]

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                cursor.execute(
                    f"UPDATE categoria SET {', '.join(sets)} WHERE id_categoria = %s RETURNING id_categoria, nombre, activo;",
                    params,
                )
                row = cursor.fetchone()
                if not row:
                    return JsonResponse({"error": "Categoría no encontrada."}, status=404)
        return JsonResponse(
            {
                "id": row[0],
                "id_categoria": row[0],
                "nombre": row[1],
                "activo": row[2],
                "actualizado": True,
                "mensaje": "Categoría actualizada y guardada en Supabase.",
            },
            status=200,
        )
    except Exception as exc:
        return JsonResponse(
            {"error": f"Error PostgreSQL al actualizar categoría: {exc}"}, status=500
        )


@csrf_exempt
def api_ubicacion_detalle(request: Any, id_ubicacion: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/ubicaciones/<id_ubicacion>/ -> edita/desactiva o encola autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    permiso = "D" if request.method == "DELETE" else "U"
    if permiso not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
        return JsonResponse({"error": f"Acceso denegado ({permiso})."}, status=403)

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        data = {}

    justificacion = _extraer_justificacion(data)
    es_eliminar = request.method == "DELETE"
    accion_req = "ELIMINACION" if es_eliminar else "MODIFICACION"
    cambios_limpios: dict[str, Any] = {}

    if es_eliminar:
        cambios_limpios["activo"] = False
    else:
        if "bodega" in data or "nombre" in data:
            bodega = sanitize_text_input(
                str(data.get("bodega", data.get("nombre", ""))).strip()
            )[:100]
            if bodega:
                cambios_limpios["bodega"] = bodega
        if "detalle" in data or "descripcion" in data:
            cambios_limpios["detalle"] = sanitize_text_input(
                str(data.get("detalle", data.get("descripcion", ""))).strip()
            )[:150]
        if isinstance(data.get("activo"), bool):
            cambios_limpios["activo"] = data["activo"]

    if justificacion or role != "ADMIN_TI":
        if not justificacion or len(justificacion) < 5:
            return JsonResponse(
                {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
                status=400,
            )
        return _encolar_autorizacion_supabase(
            request=request,
            tabla_afectada="ubicacion",
            pk_col="id_ubicacion",
            id_registro=id_ubicacion,
            accion=accion_req,
            justificacion=justificacion,
            datos_propuestos=cambios_limpios,
            etiqueta_registro=cambios_limpios.get("bodega", f"ID #{id_ubicacion}"),
        )

    if not cambios_limpios:
        return JsonResponse({"error": "No hay campos válidos para actualizar."}, status=400)

    id_usr = _resolver_id_usuario_despacho(request) or 1
    sets = [f"{col} = %s" for col in cambios_limpios]
    params = list(cambios_limpios.values()) + [id_ubicacion]

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                cursor.execute(
                    f"UPDATE ubicacion SET {', '.join(sets)} WHERE id_ubicacion = %s RETURNING id_ubicacion;",
                    params,
                )
                if not cursor.fetchone():
                    return JsonResponse({"error": "Ubicación no encontrada."}, status=404)
        return JsonResponse(
            {
                "id": id_ubicacion,
                "id_ubicacion": id_ubicacion,
                "actualizado": True,
                "mensaje": "Bodega/Ubicación actualizada y guardada en Supabase.",
            },
            status=200,
        )
    except Exception as exc:
        return JsonResponse(
            {"error": f"Error PostgreSQL al actualizar ubicación: {exc}"}, status=500
        )

def _resolver_id_rol_pg(cursor: Any, rol_valor: Any, id_rol_raw: Any = None) -> int | None:
    """Resuelve id_rol en Supabase a partir de id_rol numérico o código/nombre de rol."""
    if id_rol_raw not in (None, ""):
        try:
            id_int = int(id_rol_raw)
            cursor.execute("SELECT id_rol FROM rol WHERE id_rol = %s LIMIT 1;", [id_int])
            row = cursor.fetchone()
            if row and row[0] is not None:
                return int(row[0])
        except (TypeError, ValueError):
            pass

    if rol_valor in (None, ""):
        return None

    try:
        id_int = int(str(rol_valor).strip())
        cursor.execute("SELECT id_rol FROM rol WHERE id_rol = %s LIMIT 1;", [id_int])
        row = cursor.fetchone()
        if row and row[0] is not None:
            return int(row[0])
    except (TypeError, ValueError):
        pass

    txt = sanitize_text_input(str(rol_valor).strip()).upper()
    if not txt:
        return None

    cursor.execute(
        "SELECT id_rol FROM rol WHERE UPPER(TRIM(nombre)) = %s LIMIT 1;",
        [txt],
    )
    row = cursor.fetchone()
    if row and row[0] is not None:
        return int(row[0])

    alias_por_id = {
        "ADMIN": 1,
        "ADMIN_TI": 1,
        "ADMINISTRADOR": 1,
        "FINANZAS": 2,
        "BODEGUERO": 3,
        "TECNICO": 4,
        "TÉCNICO": 4,
        "SUPERVISOR": 5,
        "SUPERVISOR_OBRAS": 5,
        "SUPERVISOR DE OBRAS": 5,
    }
    if txt in alias_por_id:
        return alias_por_id[txt]

    for clave, id_fallback in alias_por_id.items():
        if clave in txt:
            return id_fallback

    return None

@csrf_exempt
def api_usuarios(request: Any) -> JsonResponse:
    """GET/POST /api/v1/usuarios/ -> consulta o registra usuarios alineados a 'usuario'."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method == "GET":
        role_perms = RBAC_MATRIX.get(role, {})
        modulo_ok = (
            "R" in role_perms.get("usuarios_roles", set())
            or "R" in role_perms.get("obras_mantencion", set())
        )
        if not modulo_ok:
            return JsonResponse(
                {
                    "error": (
                        f"Acceso denegado para rol '{role}' en módulo 'usuarios_roles' (R)."
                    )
                },
                status=403,
            )

        usuarios_bd: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT u.id_usuario, u.nombres, u.apellidos, u.rut,
                           u.correo_electronico, u.telefono, u.usuario, u.activo,
                           u.id_rol, r.nombre
                    FROM usuario u
                    LEFT JOIN rol r ON r.id_rol = u.id_rol
                    ORDER BY u.id_usuario ASC;
                    """
                )
                for r in cursor.fetchall():
                    usuarios_bd.append(
                        {
                            "id": r[0],
                            "id_usuario": r[0],
                            "nombres": r[1],
                            "apellidos": r[2],
                            "rut": r[3],
                            "email": r[4],
                            "correo_electronico": r[4],
                            "telefono": r[5],
                            "username": r[6],
                            "usuario": r[6],
                            "activo": r[7],
                            "id_rol": r[8],
                            "rol": r[9] or role,
                        }
                    )
        except Exception:
            usuarios_bd = []

        if usuarios_bd:
            return JsonResponse(
                {"usuarios": usuarios_bd, "total": len(usuarios_bd)}, status=200
            )

        usuarios_fallback = [
            {"id": "usr_adm_01", "id_rol": 1, "email": "admin@fyag.cl", "rol": "ADMIN_TI", "activo": True},
            {"id": "usr_fin_01", "id_rol": 2, "email": "finanzas@fyag.cl", "rol": "FINANZAS", "activo": True},
            {"id": "usr_bod_01", "id_rol": 3, "email": "bodeguero@fyag.cl", "rol": "BODEGUERO", "activo": True},
            {"id": "usr_tec_01", "id_rol": 4, "email": "tecnico@fyag.cl", "rol": "TECNICO", "activo": True},
            {"id": "usr_sup_02", "id_rol": 5, "email": "supervisor@fyag.cl", "rol": "SUPERVISOR_OBRAS", "activo": True},
        ]
        return JsonResponse(
            {"usuarios": usuarios_fallback, "total": len(usuarios_fallback)}, status=200
        )

    if request.method == "POST":
        if "C" not in RBAC_MATRIX.get(role, {}).get("usuarios_roles", set()):
            return JsonResponse(
                {
                    "error": (
                        f"Acceso denegado para rol '{role}' en módulo 'usuarios_roles' (C)."
                    )
                },
                status=403,
            )
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        from models.seguridad_model import hash_password

        nombres = sanitize_text_input(
            str(data.get("nombres", data.get("nombre", ""))).strip()
        )
        apellidos = sanitize_text_input(str(data.get("apellidos", "")).strip())
        rut = sanitize_text_input(str(data.get("rut", "")).strip())
        telefono = sanitize_text_input(str(data.get("telefono", "")).strip())
        email = sanitize_text_input(
            str(
                data.get("email", data.get("correo_electronico", data.get("correo", "")))
            ).strip()
        )
        username = sanitize_text_input(
            str(data.get("username", data.get("usuario", ""))).strip()
        )
        rol_asignado = sanitize_text_input(
            str(data.get("rol", data.get("role", ""))).strip()
        ).upper()
        id_rol_raw = data.get("id_rol")

        password_plana = str(data.get("password") or data.get("contrasena") or "").strip()
        password_hash_raw = str(data.get("password_hash", "")).strip()
        if password_plana:
            password_hash = hash_password(password_plana)
        elif password_hash_raw and password_hash_raw != "pendiente_hash":
            password_hash = password_hash_raw
        else:
            return JsonResponse(
                {"error": "Debe ingresar una contraseña válida para el usuario."},
                status=400,
            )

        if not email or not nombres:
            return JsonResponse(
                {"error": "Nombres y correo electrónico son obligatorios."}, status=400
            )

        id_usuario_bd = None
        id_rol = 1
        nombre_rol_bd = rol_asignado or "ADMIN_TI"
        try:
            with connection.cursor() as cursor:
                id_rol = _resolver_id_rol_pg(cursor, rol_asignado, id_rol_raw) or 1
                cursor.execute("SELECT nombre FROM rol WHERE id_rol = %s LIMIT 1;", [id_rol])
                row_nom_rol = cursor.fetchone()
                if row_nom_rol and row_nom_rol[0]:
                    nombre_rol_bd = str(row_nom_rol[0])

                cursor.execute(
                    """
                    INSERT INTO usuario (
                        id_rol, nombres, apellidos, rut, correo_electronico,
                        telefono, usuario, password_hash, activo
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                    RETURNING id_usuario;
                    """,
                    [
                        id_rol,
                        nombres[:100],
                        apellidos[:100],
                        rut[:12],
                        email[:100],
                        telefono[:9],
                        (username or email)[:100],
                        password_hash[:255],
                    ],
                )
                id_usuario_bd = int(cursor.fetchone()[0])
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al registrar usuario en BD: {exc}"},
                status=400,
            )

        nuevo_usuario = {
            "id": id_usuario_bd,
            "id_usuario": id_usuario_bd,
            "id_rol": id_rol,
            "nombres": nombres,
            "apellidos": apellidos,
            "rut": rut,
            "telefono": telefono,
            "email": email,
            "correo_electronico": email,
            "username": username or email,
            "usuario": username or email,
            "rol": nombre_rol_bd,
            "activo": True,
        }
        return JsonResponse(
            {"usuario": nuevo_usuario, "mensaje": "Usuario registrado correctamente."},
            status=201,
        )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@require_rbac("inventario_bodega", "R")
def api_cardex(request: Any) -> JsonResponse:
    """GET /api/v1/cardex/ -> consulta movimientos registrados en 'cardex'."""
    if request.method != "GET":
        return JsonResponse({"error": "Método no permitido."}, status=405)

    tipo_filtro = _norm_tipo_cardex(
        sanitize_text_input(str(request.GET.get("tipo", "")).strip())
    )
    movimientos = listar_movimientos_cardex()
    if tipo_filtro and tipo_filtro not in ("todos", "todos los tipos"):
        movimientos = [
            m for m in movimientos if _norm_tipo_cardex(str(m.get("tipo", ""))) == tipo_filtro
        ]

    return JsonResponse({"movimientos": movimientos, "total": len(movimientos)}, status=200)


@csrf_exempt
def api_solicitud_detalle(request: Any, id_solicitud: int) -> JsonResponse:
    """PATCH/PUT /api/v1/solicitudes/<id_solicitud>/ -> aprueba o rechaza una solicitud."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PATCH", "PUT"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    role_perms = RBAC_MATRIX.get(role, {})
    puede_actualizar = (
        "U" in role_perms.get("obras_mantencion", set())
        or "U" in role_perms.get("autorizaciones", set())
    )
    if not puede_actualizar:
        return JsonResponse(
            {"error": f"Acceso denegado para rol '{role}' en módulo 'obras_mantencion' (U)."},
            status=403,
        )

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    nuevo_estado = sanitize_text_input(str(data.get("estado", "")).strip()).upper()
    if nuevo_estado not in ("APROBADA", "RECHAZADA", "PENDIENTE"):
        return JsonResponse(
            {"error": "Estado inválido. Use APROBADA, RECHAZADA o PENDIENTE."},
            status=400,
        )

    obs_raw = (
        data.get("observacion")
        or data.get("observaciones")
        or data.get("comentarios")
        or data.get("comentario")
        or data.get("detalle")
        or data.get("motivo")
        or ""
    )
    observacion = sanitize_text_input(str(obs_raw).strip())

    cols_sol = _columnas_tabla_pg("solicitud_articulo")
    if not cols_sol:
        return JsonResponse(
            {"error": "La tabla solicitud_articulo no existe en la base de datos."},
            status=500,
        )

    pk_col = "id_solicitud" if "id_solicitud" in cols_sol else "id"
    id_usr = _resolver_id_usuario_despacho(request) or 1

    col_estado = next(
        (
            c
            for c in (
                "estado",
                "estado_solicitud",
                "estado_aprobacion",
                "estatus",
                "estado_req",
            )
            if c in cols_sol
        ),
        None,
    )

    col_obs = next(
        (
            c
            for c in (
                "observacion",
                "observaciones",
                "comentarios",
                "comentario",
                "detalle",
                "motivo_rechazo",
                "observacion_supervisor",
                "justificacion",
                "motivo",
            )
            if c in cols_sol
        ),
        None,
    )

    sets: list[str] = []
    params: list[Any] = []

    if col_estado:
        sets.append(f"{col_estado} = %s")
        params.append(nuevo_estado)

    if col_obs and observacion:
        sets.append(f"{col_obs} = %s")
        params.append(observacion[:500])

    # Respaldo si la tabla no tiene columnas de estado ni observación:
    # toca una columna válida para registrar la resolución sin bloquear el flujo.
    if not sets:
        if "fecha" in cols_sol:
            sets.append("fecha = %s")
            params.append(datetime.now(timezone.utc))
        elif "id_usuario" in cols_sol:
            sets.append("id_usuario = %s")
            params.append(int(id_usr))

    params.append(int(id_solicitud))

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                cursor.execute(f"SELECT {pk_col} FROM solicitud_articulo WHERE {pk_col} = %s;", [int(id_solicitud)])
                if cursor.fetchone() is None:
                    return JsonResponse({"error": "Solicitud no encontrada."}, status=404)

                if sets:
                    cursor.execute(
                        f"UPDATE solicitud_articulo SET {', '.join(sets)} WHERE {pk_col} = %s;",
                        params,
                    )

                # Al aprobar, descontar stock del detalle y dejar movimiento en cardex
                if nuevo_estado == "APROBADA" and _columnas_tabla_pg("detalle_solicitud"):
                    cursor.execute(
                        """
                        SELECT id_articulo, cantidad
                        FROM detalle_solicitud
                        WHERE id_solicitud = %s;
                        """,
                        [int(id_solicitud)],
                    )
                    lineas = cursor.fetchall()
                    for id_art_raw, cant_raw in lineas:
                        if id_art_raw is None or cant_raw is None:
                            continue
                        id_art = int(id_art_raw)
                        cant = int(cant_raw)
                        if cant <= 0:
                            continue

                        cursor.execute(
                            "SELECT stock_actual, precio FROM articulo WHERE id_articulo = %s FOR UPDATE;",
                            [id_art],
                        )
                        row_art = cursor.fetchone()
                        if row_art:
                            stock_actual = int(row_art[0] or 0)
                            if stock_actual < cant:
                                raise ValueError(
                                    f"Stock insuficiente para artículo #{id_art} (disponible: {stock_actual}, solicitado: {cant})."
                                )
                            nuevo_stock = stock_actual - cant
                            nuevo_estado_art = "sin stock" if nuevo_stock <= 0 else "en bodega"
                            costo_unit = float(row_art[1] or 0.0)
                            cursor.execute(
                                "UPDATE articulo SET stock_actual = %s, estado = %s WHERE id_articulo = %s;",
                                [nuevo_stock, nuevo_estado_art, id_art],
                            )
                            _registrar_cardex_sql(
                                id_articulo=id_art,
                                id_usuario=id_usr,
                                tipo_sql="salida",
                                cantidad=cant,
                                stock_resultante=nuevo_stock,
                                costo_unitario=costo_unit,
                            )
    except ValueError as ve:
        return JsonResponse({"error": str(ve)}, status=400)
    except Exception as exc:
        return JsonResponse(
            {"error": f"Error PostgreSQL al actualizar solicitud: {exc}"},
            status=500,
        )

    return JsonResponse(
        {
            "id": int(id_solicitud),
            "id_solicitud": int(id_solicitud),
            "estado": nuevo_estado,
            "observacion": observacion,
            "columna_estado_bd": col_estado,
            "mensaje": f"Solicitud {nuevo_estado.lower()} correctamente.",
        },
        status=200,
    )


@csrf_exempt
@require_rbac("obras_mantencion", "R")
def api_obras(request: Any) -> JsonResponse:
    """GET/POST /api/v1/obras/ -> lista o crea obras reales en PostgreSQL."""
    cols_obra = _columnas_tabla_pg("obra")
    pk_col = "id_obra" if "id_obra" in cols_obra else "id"

    if request.method == "GET":
        obras: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                mapa_clientes: dict[Any, str] = {}
                if _columnas_tabla_pg("cliente"):
                    cursor.execute("SELECT * FROM cliente;")
                    cli_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        c_rec = dict(zip(cli_cols, r))
                        cid = c_rec.get("id_cliente") or c_rec.get("id")
                        mapa_clientes[cid] = str(
                            c_rec.get("razon_social")
                            or c_rec.get("nombre_razon_social")
                            or c_rec.get("nombre")
                            or f"Cliente #{cid}"
                        )

                mapa_usuarios: dict[Any, str] = {}
                if _columnas_tabla_pg("usuario"):
                    cursor.execute("SELECT * FROM usuario;")
                    usr_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        u_rec = dict(zip(usr_cols, r))
                        uid = u_rec.get("id_usuario") or u_rec.get("id")
                        nombre_u = (
                            f"{u_rec.get('nombres', '')} {u_rec.get('apellidos', '')}".strip()
                            or u_rec.get("nombre")
                            or u_rec.get("username")
                            or f"Usuario #{uid}"
                        )
                        mapa_usuarios[uid] = str(nombre_u)

                mapa_observaciones: dict[Any, list[str]] = {}
                obs_cargadas = False
                for tabla_obs in ("observacion_obra", "obra_observacion"):
                    if _columnas_tabla_pg(tabla_obs):
                        cursor.execute(f"SELECT * FROM {tabla_obs} ORDER BY 1 DESC;")
                        o_cols = [c[0] for c in cursor.description] if cursor.description else []
                        for r in cursor.fetchall():
                            orec = dict(zip(o_cols, r))
                            oid = orec.get("id_obra")
                            txt_obs = str(
                                orec.get("observacion")
                                or orec.get("observaciones")
                                or orec.get("detalle")
                                or ""
                            ).strip()
                            if oid is not None and txt_obs:
                                mapa_observaciones.setdefault(oid, []).append(txt_obs)
                        obs_cargadas = True
                        break

                if not obs_cargadas and _columnas_tabla_pg("reporte"):
                    cursor.execute(
                        """
                        SELECT id_obra, observaciones
                        FROM reporte
                        WHERE observaciones IS NOT NULL AND TRIM(observaciones) <> ''
                        ORDER BY id_reporte DESC;
                        """
                    )
                    for r in cursor.fetchall():
                        oid, txt_obs = r[0], str(r[1] or "").strip()
                        if oid is not None and txt_obs:
                            mapa_observaciones.setdefault(oid, []).append(txt_obs)

                cursor.execute(f"SELECT * FROM obra ORDER BY {pk_col} DESC;")
                filas = cursor.fetchall()
                headers = [c[0] for c in cursor.description] if cursor.description else []

                for row in filas:
                    rec = dict(zip(headers, row))
                    if "activo" in rec and rec["activo"] is False:
                        continue
                    oid = rec.get(pk_col)
                    uid = rec.get("id_usuario")
                    cid = rec.get("id_cliente")
                    nombre_obra = (
                        rec.get("nombre")
                        or rec.get("descripcion")
                        or rec.get("codigo")
                        or f"Obra #{oid}"
                    )

                    obs_raw_lista = mapa_observaciones.get(oid, [])
                    obs_limpias: list[str] = []
                    for item_obs in obs_raw_lista:
                        txt = str(item_obs or "").strip()
                        if txt and txt not in obs_limpias:
                            obs_limpias.append(txt)

                    obs_texto = (
                        obs_limpias[0]
                        if obs_limpias
                        else str(rec.get("observacion") or "").strip()
                    )

                    obras.append(
                        {
                            "id": oid,
                            "id_obra": oid,
                            "codigo": rec.get("codigo") or f"OB-{str(oid).zfill(3)}",
                            "nombre": nombre_obra,
                            "descripcion": rec.get("descripcion") or nombre_obra,
                            "tipo": rec.get("tipo") or rec.get("tipo_obra") or "instalación",
                            "estado": rec.get("estado") or "pendiente",
                            "porcentaje_avance": rec.get("porcentaje_avance", 0),
                            "observacion": obs_texto,
                            "observaciones": obs_limpias,
                            "id_cliente": cid,
                            "cliente_nombre": mapa_clientes.get(cid, "Sin cliente"),
                            "id_usuario": uid,
                            "usuario_nombre": mapa_usuarios.get(uid, "Sin asignar"),
                            "fecha_inicio": str(rec["fecha_inicio"]) if rec.get("fecha_inicio") else "",
                            "fecha_termino": str(rec["fecha_termino"]) if rec.get("fecha_termino") else "",
                            "activo": rec.get("activo", True),
                        }
                    )
        except Exception as exc:
            return JsonResponse({"obras": [], "total": 0, "warning": str(exc)}, status=200)

        return JsonResponse({"obras": obras, "total": len(obras)}, status=200)

    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        if "nombre" not in data and "codigo_obra" in data:
            return registrar_avance_obra(request)

        nombre = sanitize_text_input(str(data.get("nombre", "")).strip())
        if not nombre:
            return JsonResponse({"error": "El nombre de la obra es obligatorio."}, status=400)

        id_usr = int(data.get("id_usuario") or _resolver_id_usuario_despacho(request) or 1)
        id_cli = data.get("id_cliente")
        tipo = sanitize_text_input(str(data.get("tipo") or "instalación").strip())
        estado = sanitize_text_input(str(data.get("estado") or "pendiente").strip()).lower()
        fecha_inicio = data.get("fecha_inicio") or None
        fecha_termino = data.get("fecha_termino") or None
        activo = bool(data.get("activo", True))

        def _parse_fecha(valor: Any) -> date | None:
            if not valor:
                return None
            txt = str(valor).strip()
            try:
                return date.fromisoformat(txt[:10])
            except ValueError:
                return None

        dt_inicio = _parse_fecha(fecha_inicio)
        dt_termino = _parse_fecha(fecha_termino)
        if dt_inicio and dt_termino and dt_termino < dt_inicio:
            return JsonResponse(
                {"error": "La fecha de término no puede ser anterior a la fecha de inicio."},
                status=400,
            )

        campos: list[str] = []
        valores: list[Any] = []
        candidatos = {
            "id_usuario": id_usr,
            "id_cliente": int(id_cli) if id_cli not in (None, "") else 1,
            "nombre": nombre,
            "tipo": tipo,
            "estado": estado,
            "fecha_inicio": fecha_inicio,
            "fecha_termino": fecha_termino,
            "activo": activo,
        }
        for col, val in candidatos.items():
            if col in cols_obra:
                campos.append(col)
                valores.append(val)

        try:
            placeholders = ", ".join(["%s"] * len(campos))
            cols_sql = ", ".join(campos)
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                    cursor.execute(
                        f"INSERT INTO obra ({cols_sql}) VALUES ({placeholders}) RETURNING {pk_col};",
                        valores,
                    )
                    nuevo_id = cursor.fetchone()[0]
            return JsonResponse(
                {
                    "id": nuevo_id,
                    "id_obra": nuevo_id,
                    "nombre": nombre,
                    "tipo": tipo,
                    "estado": estado,
                    "activo": activo,
                },
                status=201,
            )
        except Exception as exc:
            return JsonResponse({"error": f"Error PostgreSQL al crear obra: {exc}"}, status=500)

    return JsonResponse({"error": "Método no permitido."}, status=405)

@csrf_exempt
def api_solicitudes(request: Any) -> JsonResponse:
    """GET/POST /api/v1/solicitudes/ -> lista o crea solicitudes de artículos."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    role_perms = RBAC_MATRIX.get(role, {})

    if request.method == "GET":
        puede_leer = (
            "R" in role_perms.get("obras_mantencion", set())
            or "R" in role_perms.get("autorizaciones", set())
            or "R" in role_perms.get("inventario_bodega", set())
        )
        if not puede_leer:
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en solicitudes (R)."},
                status=403,
            )

        try:
            solicitudes = listar_solicitudes_sql()
            if not isinstance(solicitudes, list):
                solicitudes = []
            return JsonResponse(
                {"solicitudes": solicitudes, "total": len(solicitudes)},
                status=200,
            )
        except Exception:
            solicitudes_bd: list[dict[str, Any]] = []
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT * FROM solicitud_articulo ORDER BY 1 DESC;")
                    cols = [c[0] for c in cursor.description] if cursor.description else []
                    for row in cursor.fetchall():
                        rec = dict(zip(cols, row))
                        sid = rec.get("id_solicitud") or rec.get("id")
                        solicitudes_bd.append(
                            {
                                "id": sid,
                                "id_solicitud": sid,
                                **rec,
                            }
                        )
            except Exception as exc:
                return JsonResponse(
                    {"error": f"Error al consultar solicitudes: {exc}"},
                    status=500,
                )
            return JsonResponse(
                {"solicitudes": solicitudes_bd, "total": len(solicitudes_bd)},
                status=200,
            )

    if request.method == "POST":
        puede_crear = (
            "C" in role_perms.get("obras_mantencion", set())
            or "C" in role_perms.get("autorizaciones", set())
            or "C" in role_perms.get("inventario_bodega", set())
        )
        if not puede_crear:
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en solicitudes (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        id_usr = _resolver_id_usuario_despacho(request) or 1
        try:
            creada = crear_solicitud_sql(data, id_usr)
            if isinstance(creada, dict) and creada.get("error"):
                return JsonResponse(
                    {"error": creada["error"]},
                    status=int(creada.get("status", 400)),
                )
            return JsonResponse({"solicitud": creada}, status=201)
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error al crear solicitud: {exc}"},
                status=500,
            )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
@require_rbac("obras_mantencion", "U")
def api_obra_detalle(request: Any, id_obra: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/obras/<id_obra>/ -> edita o elimina obra previa autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    permiso_requerido = "D" if request.method == "DELETE" else "U"
    if permiso_requerido not in RBAC_MATRIX.get(role, {}).get("obras_mantencion", set()):
        return JsonResponse(
            {
                "error": (
                    f"Acceso denegado para rol '{role}' en módulo 'obras_mantencion' "
                    f"({permiso_requerido})."
                )
            },
            status=403,
        )

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        data = {}

    if not isinstance(data, dict):
        data = {}

    justificacion = _extraer_justificacion(data)
    if not justificacion or len(justificacion) < 5:
        return JsonResponse(
            {"error": "Debe ingresar una justificación obligatoria (mínimo 5 caracteres)."},
            status=400,
        )

    cols_obra = _columnas_tabla_pg("obra")
    pk_col = "id_obra" if "id_obra" in cols_obra else "id"

    # Detectar eliminación (DELETE o desactivación lógica vía PATCH/PUT con activo=False)
    solo_desactivar = (
        request.method in ("PUT", "PATCH")
        and "activo" in data
        and data.get("activo") is False
        and not any(
            k in data
            for k in ("id_usuario", "id_cliente", "nombre", "tipo", "estado", "fecha_inicio", "fecha_termino")
        )
    )
    es_eliminacion = request.method == "DELETE" or solo_desactivar

    if es_eliminacion:
        return _encolar_autorizacion_supabase(
            request=request,
            tabla_afectada="obra",
            pk_col=pk_col,
            id_registro=id_obra,
            accion="eliminar",
            justificacion=justificacion,
            datos_propuestos={"activo": False},
            etiqueta_registro=f"Obra #{id_obra}",
        )

    propuestos: dict[str, Any] = {}
    for campo in (
        "id_usuario",
        "id_cliente",
        "nombre",
        "tipo",
        "estado",
        "fecha_inicio",
        "fecha_termino",
        "activo",
    ):
        if campo in data and campo in cols_obra:
            val = data[campo]
            if val == "" and campo in ("fecha_inicio", "fecha_termino"):
                val = None
            elif campo in ("id_usuario", "id_cliente") and val not in (None, ""):
                try:
                    val = int(val)
                except (TypeError, ValueError):
                    return JsonResponse({"error": f"{campo} debe ser entero."}, status=400)
            elif campo == "activo":
                val = bool(val)
            elif isinstance(val, str):
                val = sanitize_text_input(val.strip())
            propuestos[campo] = val

    if not propuestos:
        return JsonResponse({"error": "No hay campos válidos para actualizar."}, status=400)

    return _encolar_autorizacion_supabase(
        request=request,
        tabla_afectada="obra",
        pk_col=pk_col,
        id_registro=id_obra,
        accion="modificar",
        justificacion=justificacion,
        datos_propuestos=propuestos,
        etiqueta_registro=str(propuestos.get("nombre") or f"Obra #{id_obra}"),
    )

@csrf_exempt
def api_obra_observaciones(request: Any, id_obra: int) -> JsonResponse:
    """GET/POST /api/v1/obras/<id_obra>/observaciones/ -> lista o registra observación en obra."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    perms_obra = RBAC_MATRIX.get(role, {}).get("obras_mantencion", set())

    if request.method == "GET":
        if "R" not in perms_obra and "C" not in perms_obra:
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en 'obras_mantencion' (R)."},
                status=403,
            )
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        r.id_reporte,
                        r.id_obra,
                        r.id_usuario,
                        r.fecha,
                        r.observaciones,
                        COALESCE(
                            NULLIF(TRIM(CONCAT(COALESCE(u.nombres, ''), ' ', COALESCE(u.apellidos, ''))), ''),
                            u.usuario,
                            'Usuario'
                        ) AS autor
                    FROM reporte r
                    LEFT JOIN usuario u ON u.id_usuario = r.id_usuario
                    WHERE r.id_obra = %s
                    ORDER BY r.id_reporte DESC;
                    """,
                    [int(id_obra)],
                )
                rows = cursor.fetchall()

            items = [
                {
                    "id": r[0],
                    "id_reporte": r[0],
                    "id_obra": r[1],
                    "id_usuario": r[2],
                    "fecha": r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3] or ""),
                    "observacion": r[4] or "",
                    "observaciones": r[4] or "",
                    "autor": r[5] or "Usuario",
                }
                for r in rows
            ]
            return JsonResponse({"observaciones": items, "total": len(items)}, status=200)
        except Exception as exc:
            return JsonResponse({"error": f"Error al listar observaciones: {exc}"}, status=500)

    if request.method != "POST":
        return JsonResponse({"error": "Método no permitido."}, status=405)

    if "C" not in perms_obra:
        return JsonResponse(
            {"error": f"Acceso denegado para rol '{role}' en 'obras_mantencion' (C)."},
            status=403,
        )

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    if not isinstance(data, dict):
        data = {}

    obs_raw = ""
    for clave in ("observacion", "observaciones", "detalle", "comentario", "texto", "nota"):
        val = data.get(clave)
        if val is not None and str(val).strip():
            obs_raw = str(val).strip()
            break

    obs = sanitize_text_input(obs_raw).strip() if obs_raw else ""
    if not obs:
        return JsonResponse({"error": "La observación es obligatoria."}, status=400)

    obs = obs[:500]
    id_usr = _resolver_id_usuario_despacho(request) or 1

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])

                guardado = False
                for tabla_obs in ("observacion_obra", "obra_observacion"):
                    cols_t = _columnas_tabla_pg(tabla_obs)
                    if cols_t:
                        c_list = []
                        v_list = []
                        for col, val in (
                            ("id_obra", int(id_obra)),
                            ("id_usuario", int(id_usr)),
                            ("observacion", obs),
                            ("observaciones", obs),
                            ("detalle", obs),
                        ):
                            if col in cols_t:
                                c_list.append(col)
                                v_list.append(val)
                        if c_list:
                            cursor.execute(
                                f"INSERT INTO {tabla_obs} ({', '.join(c_list)}) VALUES ({', '.join(['%s'] * len(c_list))});",
                                v_list,
                            )
                            guardado = True
                            break

                if not guardado:
                    cols_rep = _columnas_tabla_pg("reporte")
                    if not cols_rep:
                        return JsonResponse(
                            {"error": "No se encontró tabla de observaciones o reportes en la BD."},
                            status=500,
                        )
                    c_rep = []
                    v_rep = []
                    if "id_obra" in cols_rep:
                        c_rep.append("id_obra")
                        v_rep.append(int(id_obra))
                    if "id_usuario" in cols_rep:
                        c_rep.append("id_usuario")
                        v_rep.append(int(id_usr))
                    if "fecha" in cols_rep:
                        c_rep.append("fecha")
                        v_rep.append(datetime.now(timezone.utc))
                    for col_txt in ("observaciones", "observacion", "detalle"):
                        if col_txt in cols_rep:
                            c_rep.append(col_txt)
                            v_rep.append(obs)
                            break

                    cursor.execute(
                        f"INSERT INTO reporte ({', '.join(c_rep)}) VALUES ({', '.join(['%s'] * len(c_rep))});",
                        v_rep,
                    )

                cols_obra_upd = _columnas_tabla_pg("obra")
                pk_obra = "id_obra" if "id_obra" in cols_obra_upd else "id"
                if "observaciones" in cols_obra_upd:
                    cursor.execute(
                        f"UPDATE obra SET observaciones = %s WHERE {pk_obra} = %s;",
                        [obs, int(id_obra)],
                    )
                elif "observacion" in cols_obra_upd:
                    cursor.execute(
                        f"UPDATE obra SET observacion = %s WHERE {pk_obra} = %s;",
                        [obs, int(id_obra)],
                    )

        return JsonResponse(
            {"id_obra": int(id_obra), "observacion": obs, "observaciones": obs},
            status=201,
        )
    except Exception as exc:
        return JsonResponse({"error": f"Error al guardar observación: {exc}"}, status=500)

@csrf_exempt
@require_rbac("inventario_bodega", "R")
def api_despachos(request: Any) -> JsonResponse:
    """GET/POST /api/v1/despachos/ -> lista o registra despachos de bodega."""
    if request.method == "GET":
        despachos: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                cols_desp = _columnas_tabla_pg("despacho")
                cursor.execute("SELECT * FROM despacho ORDER BY 1 DESC;")
                filas = cursor.fetchall()
                headers = [c[0] for c in cursor.description] if cursor.description else []

                tabla_det = (
                    "detalle_despacho"
                    if _columnas_tabla_pg("detalle_despacho")
                    else ("despacho_detalle" if _columnas_tabla_pg("despacho_detalle") else None)
                )
                cols_det = _columnas_tabla_pg(tabla_det) if tabla_det else set()

                mapa_clientes: dict[Any, str] = {}
                if _columnas_tabla_pg("cliente"):
                    cursor.execute("SELECT * FROM cliente;")
                    cli_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        c_rec = dict(zip(cli_cols, r))
                        c_id = c_rec.get("id_cliente") or c_rec.get("id")
                        nombre_cli = (
                            c_rec.get("razon_social")
                            or c_rec.get("nombre_razon_social")
                            or f"{c_rec.get('nombres', '')} {c_rec.get('apellidos', '')}".strip()
                            or f"Cliente #{c_id}"
                        )
                        if c_id is not None:
                            mapa_clientes[c_id] = nombre_cli

                mapa_obras: dict[Any, str] = {}
                if _columnas_tabla_pg("obra"):
                    cursor.execute("SELECT * FROM obra;")
                    obra_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        o_rec = dict(zip(obra_cols, r))
                        o_id = o_rec.get("id_obra") or o_rec.get("id")
                        o_nom = (
                            o_rec.get("nombre")
                            or o_rec.get("descripcion")
                            or o_rec.get("codigo")
                            or f"Obra #{o_id}"
                        )
                        if o_id is not None:
                            mapa_obras[o_id] = o_nom

                mapa_usuarios: dict[Any, str] = {}
                if _columnas_tabla_pg("usuario"):
                    cursor.execute(
                        """
                        SELECT id_usuario,
                               COALESCE(
                                   NULLIF(TRIM(CONCAT(COALESCE(nombres, ''), ' ', COALESCE(apellidos, ''))), ''),
                                   usuario
                               )
                        FROM usuario;
                        """
                    )
                    mapa_usuarios = {r[0]: r[1] for r in cursor.fetchall()}

                mapa_articulos: dict[Any, tuple[str, str]] = {}
                if _columnas_tabla_pg("articulo"):
                    cursor.execute("SELECT id_articulo, nombre, unidad_de_medida FROM articulo;")
                    mapa_articulos = {r[0]: (r[1], r[2]) for r in cursor.fetchall()}

                for fila in filas:
                    rec = dict(zip(headers, fila))
                    id_desp = rec.get("id_despacho") or rec.get("id")
                    id_cli = rec.get("id_cliente")
                    id_obr = rec.get("id_obra")
                    id_usr = rec.get("id_usuario")

                    detalles_lista: list[dict[str, Any]] = []
                    if tabla_det and id_desp is not None and headers:
                        col_fk = "id_despacho" if "id_despacho" in cols_det else headers[0]
                        cursor.execute(
                            f"SELECT * FROM {tabla_det} WHERE {col_fk} = %s ORDER BY 1 ASC;",
                            [id_desp],
                        )
                        det_headers = [c[0] for c in cursor.description] if cursor.description else []
                        for d_row in cursor.fetchall():
                            d_rec = dict(zip(det_headers, d_row))
                            id_art = d_rec.get("id_articulo")
                            art_info = mapa_articulos.get(id_art, (f"Artículo #{id_art}", "unidad"))
                            detalles_lista.append(
                                {
                                    "id_detalle": (
                                        d_rec.get("id_detalle")
                                        or d_rec.get("id_detalle_despacho")
                                        or d_rec.get("id")
                                    ),
                                    "id_articulo": id_art,
                                    "articulo_nombre": art_info[0],
                                    "unidad_de_medida": art_info[1] or "unidad",
                                    "cantidad": d_rec.get("cantidad", 1),
                                }
                            )

                    f_desp = rec.get("fecha_despacho") or rec.get("fecha") or ""
                    f_ent = rec.get("fecha_entrega") or ""

                    despachos.append(
                        {
                            "id": id_desp,
                            "id_despacho": id_desp,
                            "numero_despacho": rec.get("numero_despacho") or f"DESP-{id_desp}",
                            "id_cliente": id_cli,
                            "cliente": mapa_clientes.get(id_cli, ""),
                            "id_obra": id_obr,
                            "obra": mapa_obras.get(id_obr, ""),
                            "id_usuario": id_usr,
                            "usuario": mapa_usuarios.get(id_usr, ""),
                            "estado": rec.get("estado") or "pendiente",
                            "observacion": rec.get("observacion") or "",
                            "fecha_despacho": str(f_desp) if f_desp else None,
                            "fecha_entrega": str(f_ent) if f_ent else None,
                            "fecha": str(f_desp) if f_desp else None,
                            "detalles": detalles_lista,
                            "tiene_detalle_tabla": "id_despacho" in cols_desp,
                        }
                    )
        except Exception:
            despachos = []

        return JsonResponse(
            {"despachos": despachos, "total": len(despachos)}, status=200
        )

    if request.method == "POST":
        role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
        if not role:
            return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)
        if "C" not in RBAC_MATRIX.get(role, {}).get("inventario_bodega", set()):
            return JsonResponse(
                {"error": f"Acceso denegado para rol '{role}' en módulo 'inventario_bodega' (C)."},
                status=403,
            )

        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        id_cliente_raw = data.get("id_cliente") or data.get("cliente_id")
        id_obra_raw = data.get("id_obra") or data.get("obra_id")
        fecha_despacho = sanitize_text_input(
            str(data.get("fecha_despacho") or data.get("fecha") or "").strip()
        )
        fecha_entrega_raw = data.get("fecha_entrega")
        fecha_entrega = (
            sanitize_text_input(str(fecha_entrega_raw).strip())
            if fecha_entrega_raw not in (None, "")
            else None
        )
        estado_desp = sanitize_text_input(
            str(data.get("estado") or "pendiente").strip()
        ).lower()
        boleta = sanitize_text_input(
            str(data.get("boleta") or data.get("comprobante") or "").strip()
        )
        direccion_entrega = sanitize_text_input(
            str(data.get("direccion_entrega") or data.get("direccion") or "").strip()
        )
        observacion = sanitize_text_input(str(data.get("observacion") or "").strip())
        detalles = data.get("detalles") or data.get("items") or []

        if not isinstance(detalles, list) or len(detalles) == 0:
            return JsonResponse(
                {"error": "Debe incluir al menos un artículo en 'detalles'."},
                status=400,
            )

        try:
            id_cliente = int(id_cliente_raw) if id_cliente_raw not in (None, "") else None
            id_obra = int(id_obra_raw) if id_obra_raw not in (None, "") else None
        except (TypeError, ValueError):
            return JsonResponse(
                {"error": "id_cliente e id_obra deben ser enteros válidos."},
                status=400,
            )

        id_usr = _resolver_id_usuario_despacho(request) or 1
        cols_desp = _columnas_tabla_pg("despacho")
        pk_desp = "id_despacho" if "id_despacho" in cols_desp else "id"
        cols_det = _columnas_tabla_pg("detalle_despacho")

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])

                    candidatos_desp = {
                        "id_cliente": id_cliente,
                        "id_usuario": id_usr,
                        "id_obra": id_obra,
                        "fecha_despacho": fecha_despacho or None,
                        "fecha_entrega": fecha_entrega,
                        "estado": estado_desp,
                        "boleta": boleta[:255] if boleta else None,
                        "direccion_entrega": direccion_entrega[:200] if direccion_entrega else None,
                    }
                    c_desp = [k for k in candidatos_desp if k in cols_desp]
                    v_desp = [candidatos_desp[k] for k in c_desp]

                    cursor.execute(
                        f"INSERT INTO despacho ({', '.join(c_desp)}) VALUES ({', '.join(['%s'] * len(c_desp))}) RETURNING {pk_desp};",
                        v_desp,
                    )
                    id_despacho_bd = int(cursor.fetchone()[0])

                    for det in detalles:
                        if not isinstance(det, dict):
                            continue
                        try:
                            id_art = int(det.get("id_articulo") or det.get("articulo_id"))
                            cant = int(det.get("cantidad", 0))
                        except (TypeError, ValueError):
                            raise ValueError("id_articulo y cantidad deben ser enteros válidos.")

                        if cant <= 0:
                            raise ValueError("La cantidad a despachar debe ser mayor a 0.")

                        cursor.execute(
                            "SELECT stock_actual, precio FROM articulo WHERE id_articulo = %s FOR UPDATE;",
                            [id_art],
                        )
                        row_art = cursor.fetchone()
                        if not row_art:
                            raise ValueError(f"Artículo {id_art} no encontrado.")

                        stock_actual = int(row_art[0] or 0)
                        precio_art = float(row_art[1] or 0.0)
                        if cant > stock_actual:
                            raise ValueError(
                                f"Stock insuficiente para artículo {id_art} (disponible: {stock_actual}, solicitado: {cant})."
                            )

                        nuevo_stock = stock_actual - cant
                        nuevo_estado_art = "sin stock" if nuevo_stock <= 0 else "en bodega"

                        cursor.execute(
                            "UPDATE articulo SET stock_actual = %s, estado = %s WHERE id_articulo = %s;",
                            [nuevo_stock, nuevo_estado_art, id_art],
                        )

                        id_detalle_desp_bd = None
                        if cols_det:
                            pk_det = "id_detalle" if "id_detalle" in cols_det else None
                            c_det = [c for c in ("id_despacho", "id_articulo", "cantidad") if c in cols_det]
                            v_det = [
                                v
                                for c, v in (
                                    ("id_despacho", id_despacho_bd),
                                    ("id_articulo", id_art),
                                    ("cantidad", cant),
                                )
                                if c in cols_det
                            ]
                            returning_sql = f" RETURNING {pk_det};" if pk_det else ";"
                            cursor.execute(
                                f"INSERT INTO detalle_despacho ({', '.join(c_det)}) VALUES ({', '.join(['%s'] * len(c_det))}){returning_sql}",
                                v_det,
                            )
                            if pk_det:
                                row_det = cursor.fetchone()
                                if row_det and row_det[0] is not None:
                                    id_detalle_desp_bd = int(row_det[0])

                        _registrar_cardex_sql(
                            id_articulo=id_art,
                            id_usuario=id_usr,
                            tipo_sql="salida",
                            cantidad=cant,
                            stock_resultante=nuevo_stock,
                            costo_unitario=precio_art,
                            id_detalle_despacho=id_detalle_desp_bd,
                        )

            return JsonResponse(
                {
                    "mensaje": "Despacho registrado correctamente.",
                    "id_despacho": id_despacho_bd,
                    "despacho": {
                        "id": id_despacho_bd,
                        "id_despacho": id_despacho_bd,
                        "estado": estado_desp,
                        "observacion": observacion,
                        **data,
                    },
                },
                status=201,
            )
        except ValueError as ve:
            return JsonResponse({"error": str(ve)}, status=400)
        except Exception as exc:
            return JsonResponse(
                {"error": f"Error PostgreSQL al guardar despacho: {exc}"},
                status=500,
            )

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
def api_usuario_detalle(request: Any, id_usuario: int) -> JsonResponse:
    """PUT/PATCH/DELETE /api/v1/usuarios/<id_usuario>/ -> actualiza/desactiva o encola autorización."""
    role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
    if not role:
        return JsonResponse({"error": "No autenticado: falta rol JWT."}, status=401)

    if request.method not in ("PUT", "PATCH", "DELETE"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    id_usr = _resolver_id_usuario_despacho(request) or 1

    try:
        data = json.loads(request.body.decode("utf-8") or "{}") if request.body else {}
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    if not isinstance(data, dict):
        data = {}

    justificacion = _extraer_justificacion(data)

    solo_desactivar = (
        request.method in ("PUT", "PATCH")
        and "activo" in data
        and data.get("activo") is False
        and not any(
            k in data
            for k in (
                "nombres",
                "nombre",
                "apellidos",
                "rut",
                "correo_electronico",
                "email",
                "correo",
                "telefono",
                "username",
                "usuario",
                "rol",
                "role",
                "id_rol",
            )
        )
    )

    es_eliminacion = request.method == "DELETE" or solo_desactivar
    permiso_requerido = "D" if es_eliminacion else "U"

    if permiso_requerido not in RBAC_MATRIX.get(role, {}).get("usuarios_roles", set()):
        return JsonResponse(
            {
                "error": (
                    f"Acceso denegado para rol '{role}' en módulo 'usuarios_roles' "
                    f"({permiso_requerido})."
                )
            },
            status=403,
        )

    if es_eliminacion:
        if role != "ADMIN_TI":
            if not justificacion or len(justificacion) < 5:
                return JsonResponse(
                    {
                        "error": (
                            "Debe ingresar una justificación obligatoria (mínimo 5 caracteres) "
                            "para enviar la eliminación/desactivación a autorización."
                        )
                    },
                    status=400,
                )
            return _encolar_autorizacion_supabase(
                request=request,
                tabla_afectada="usuario",
                pk_col="id_usuario",
                id_registro=id_usuario,
                accion="ELIMINACION",
                justificacion=justificacion,
                datos_propuestos={"activo": False},
                etiqueta_registro=f"Usuario #{id_usuario}",
            )

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                    cursor.execute(
                        "SELECT id_usuario FROM usuario WHERE id_usuario = %s;",
                        [id_usuario],
                    )
                    if cursor.fetchone() is None:
                        return JsonResponse({"error": "Usuario no encontrado."}, status=404)
                    cursor.execute(
                        "UPDATE usuario SET activo = FALSE WHERE id_usuario = %s;",
                        [id_usuario],
                    )
        except Exception as exc:
            return JsonResponse({"error": f"Error al desactivar usuario: {exc}"}, status=500)

        return JsonResponse(
            {"id_usuario": id_usuario, "eliminado": True, "mensaje": "Usuario desactivado correctamente."},
            status=200,
        )

    campos_sql: list[str] = []
    valores_sql: list[Any] = []
    propuestos_usr: dict[str, Any] = {}

    if "nombres" in data or "nombre" in data:
        val = sanitize_text_input(str(data.get("nombres", data.get("nombre", ""))).strip())
        if val:
            campos_sql.append("nombres = %s")
            valores_sql.append(val[:100])
            propuestos_usr["nombres"] = val[:100]

    if "apellidos" in data:
        val = sanitize_text_input(str(data.get("apellidos", "")).strip())
        campos_sql.append("apellidos = %s")
        valores_sql.append(val[:100])
        propuestos_usr["apellidos"] = val[:100]

    if "rut" in data:
        val = sanitize_text_input(str(data.get("rut", "")).strip())
        campos_sql.append("rut = %s")
        valores_sql.append(val[:12])
        propuestos_usr["rut"] = val[:12]

    if "correo_electronico" in data or "email" in data or "correo" in data:
        val = sanitize_text_input(
            str(data.get("correo_electronico", data.get("email", data.get("correo", "")))).strip()
        )
        if val:
            campos_sql.append("correo_electronico = %s")
            valores_sql.append(val[:100])
            propuestos_usr["correo_electronico"] = val[:100]

    if "telefono" in data:
        val = sanitize_text_input(str(data.get("telefono", "")).strip())
        campos_sql.append("telefono = %s")
        valores_sql.append(val[:9])
        propuestos_usr["telefono"] = val[:9]

    if "username" in data or "usuario" in data:
        val = sanitize_text_input(str(data.get("username", data.get("usuario", ""))).strip())
        if val:
            campos_sql.append("usuario = %s")
            valores_sql.append(val[:100])
            propuestos_usr["usuario"] = val[:100]

    if "activo" in data:
        campos_sql.append("activo = %s")
        valores_sql.append(bool(data.get("activo")))
        propuestos_usr["activo"] = bool(data.get("activo"))

    rol_nombre = data.get("rol", data.get("role"))
    id_rol_raw = data.get("id_rol")
    id_rol_resuelto = None
    if rol_nombre not in (None, "") or id_rol_raw not in (None, ""):
        with connection.cursor() as cursor:
            id_rol_resuelto = _resolver_id_rol_pg(cursor, rol_nombre, id_rol_raw)
        if id_rol_resuelto is not None:
            propuestos_usr["id_rol"] = id_rol_resuelto

    if role != "ADMIN_TI":
        if not justificacion or len(justificacion) < 5:
            return JsonResponse(
                {
                    "error": (
                        "Debe ingresar una justificación obligatoria (mínimo 5 caracteres) "
                        "para enviar la modificación de usuario a autorización."
                    )
                },
                status=400,
            )
        return _encolar_autorizacion_supabase(
            request=request,
            tabla_afectada="usuario",
            pk_col="id_usuario",
            id_registro=id_usuario,
            accion="MODIFICACION",
            justificacion=justificacion,
            datos_propuestos=propuestos_usr,
            etiqueta_registro=propuestos_usr.get("usuario", f"Usuario #{id_usuario}"),
        )

    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])

                if id_rol_resuelto is not None:
                    campos_sql.append("id_rol = %s")
                    valores_sql.append(int(id_rol_resuelto))

                if campos_sql:
                    valores_sql.append(id_usuario)
                    cursor.execute(
                        f"UPDATE usuario SET {', '.join(campos_sql)} WHERE id_usuario = %s;",
                        valores_sql,
                    )
                    if cursor.rowcount == 0:
                        return JsonResponse({"error": "Usuario no encontrado."}, status=404)
    except Exception as exc:
        return JsonResponse({"error": f"Error al actualizar usuario: {exc}"}, status=500)

    return JsonResponse(
        {
            "id_usuario": id_usuario,
            "id_rol": id_rol_resuelto,
            "mensaje": "Usuario actualizado correctamente.",
        },
        status=200,
    )


@csrf_exempt
@require_rbac("inventario_bodega", "U")
def api_despacho_detalle(request: Any, id_despacho: int) -> JsonResponse:
    """PATCH /api/v1/despachos/<id_despacho>/ -> actualiza estado real en PostgreSQL."""
    if request.method not in ("PATCH", "PUT"):
        return JsonResponse({"error": "Método no permitido."}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    nuevo_estado = sanitize_text_input(str(data.get("estado", "")).strip()).lower()
    if not nuevo_estado:
        return JsonResponse({"error": "estado es obligatorio."}, status=400)

    try:
        cols_desp = _columnas_tabla_pg("despacho")
        pk_col = "id_despacho" if "id_despacho" in cols_desp else "id"
        id_usr = _resolver_id_usuario_despacho(request) or 1
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                cursor.execute(
                    f"UPDATE despacho SET estado = %s WHERE {pk_col} = %s;",
                    [nuevo_estado, id_despacho],
                )
        return JsonResponse({"id_despacho": id_despacho, "estado": nuevo_estado}, status=200)
    except Exception as exc:
        return JsonResponse(
            {"error": f"Error PostgreSQL al actualizar despacho: {exc}"},
            status=500,
        )


@csrf_exempt
@require_rbac("inventario_bodega", "R")
def api_recepciones(request: Any) -> JsonResponse:
    """GET/POST /api/v1/recepciones/ -> lista o registra recepciones de compra."""
    tabla_rec = None
    for candidata in ("recepcion_compra", "recepcion", "recepciones"):
        if _columnas_tabla_pg(candidata):
            tabla_rec = candidata
            break

    if request.method == "GET":
        recepciones: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                mapa_facturas: dict[Any, dict[str, Any]] = {}
                mapa_prov: dict[Any, str] = {}
                if _columnas_tabla_pg("proveedor"):
                    cursor.execute("SELECT * FROM proveedor;")
                    p_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        pr = dict(zip(p_cols, r))
                        pid = pr.get("id_proveedor") or pr.get("id")
                        mapa_prov[pid] = str(
                            pr.get("razon_social") or pr.get("nombre") or f"Proveedor #{pid}"
                        )

                if _columnas_tabla_pg("factura"):
                    cursor.execute("SELECT * FROM factura;")
                    f_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        fr = dict(zip(f_cols, r))
                        fid = fr.get("id_factura") or fr.get("id")
                        pid = fr.get("id_proveedor")
                        mapa_facturas[fid] = {
                            "numero": fr.get("numero_factura") or fr.get("numero") or f"FAC-{fid}",
                            "proveedor": mapa_prov.get(pid, "Sin proveedor"),
                        }

                if not tabla_rec:
                    cursor.execute(
                        """
                        CREATE TABLE IF NOT EXISTS recepcion_compra (
                            id_recepcion SERIAL PRIMARY KEY,
                            id_factura INTEGER NOT NULL,
                            id_usuario INTEGER DEFAULT 1,
                            fecha_entrega DATE,
                            fecha_recepcion DATE,
                            firma VARCHAR(255),
                            observaciones TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                        """
                    )
                    tabla_rec = "recepcion_compra"

                cols_r = _columnas_tabla_pg(tabla_rec)
                pk_r = "id_recepcion" if "id_recepcion" in cols_r else "id"
                cursor.execute(f"SELECT * FROM {tabla_rec} ORDER BY {pk_r} DESC;")
                r_cols = [c[0] for c in cursor.description] if cursor.description else []
                for row in cursor.fetchall():
                    rec = dict(zip(r_cols, row))
                    rid = rec.get(pk_r)
                    fid = rec.get("id_factura")
                    f_info = mapa_facturas.get(fid, {})
                    recepciones.append(
                        {
                            "id": rid,
                            "id_recepcion": rid,
                            "id_factura": fid,
                            "factura_numero": f_info.get("numero", f"#{fid}"),
                            "proveedor_nombre": f_info.get("proveedor", "Proveedor"),
                            "fecha_entrega": str(rec.get("fecha_entrega") or ""),
                            "fecha_recepcion": str(rec.get("fecha_recepcion") or ""),
                            "firma": rec.get("firma") or rec.get("firma_recepcion") or "",
                            "observaciones": rec.get("observaciones") or rec.get("observacion") or "",
                        }
                    )
        except Exception as exc:
            return JsonResponse({"recepciones": [], "warning": str(exc)}, status=200)

        return JsonResponse({"recepciones": recepciones, "total": len(recepciones)}, status=200)

    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        id_factura = data.get("id_factura")
        if not id_factura:
            return JsonResponse({"error": "Debe seleccionar una factura."}, status=400)

        fecha_entrega = data.get("fecha_entrega") or None
        fecha_recepcion = data.get("fecha_recepcion") or None
        firma = sanitize_text_input(str(data.get("firma") or "").strip())
        observaciones = sanitize_text_input(str(data.get("observaciones") or "").strip())
        id_usr = _resolver_id_usuario_despacho(request) or 1

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                    if not tabla_rec:
                        cursor.execute(
                            """
                            CREATE TABLE IF NOT EXISTS recepcion_compra (
                                id_recepcion SERIAL PRIMARY KEY,
                                id_factura INTEGER NOT NULL,
                                id_usuario INTEGER DEFAULT 1,
                                fecha_entrega DATE,
                                fecha_recepcion DATE,
                                firma VARCHAR(255),
                                observaciones TEXT,
                                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                            );
                            """
                        )
                        tabla_rec = "recepcion_compra"

                    cols_r = _columnas_tabla_pg(tabla_rec)
                    pk_r = "id_recepcion" if "id_recepcion" in cols_r else "id"
                    candidatos = {
                        "id_factura": int(id_factura),
                        "id_usuario": int(id_usr),
                        "fecha_entrega": fecha_entrega,
                        "fecha_recepcion": fecha_recepcion,
                        "firma": firma,
                        "firma_recepcion": firma,
                        "observaciones": observaciones,
                        "observacion": observaciones,
                    }
                    c_list = [k for k in candidatos if k in cols_r]
                    v_list = [candidatos[k] for k in c_list]
                    cursor.execute(
                        f"INSERT INTO {tabla_rec} ({', '.join(c_list)}) VALUES ({', '.join(['%s']*len(c_list))}) RETURNING {pk_r};",
                        v_list,
                    )
                    nuevo_id = cursor.fetchone()[0]
            return JsonResponse(
                {
                    "id": nuevo_id,
                    "id_recepcion": nuevo_id,
                    "id_factura": int(id_factura),
                    "fecha_entrega": fecha_entrega or "",
                    "fecha_recepcion": fecha_recepcion or "",
                    "firma": firma,
                    "observaciones": observaciones,
                },
                status=201,
            )
        except Exception as exc:
            return JsonResponse({"error": f"Error PostgreSQL al guardar recepción: {exc}"}, status=500)

    return JsonResponse({"error": "Método no permitido."}, status=405)


@csrf_exempt
@require_rbac("inventario_bodega", "R")
def api_reportes(request: Any) -> JsonResponse:
    """GET/POST /api/v1/reportes/ -> lista o registra diagnósticos / reportes técnicos."""
    tabla_rep = None
    for candidata in ("reporte_tecnico", "diagnostico_tecnico", "diagnostico", "reporte"):
        if _columnas_tabla_pg(candidata):
            tabla_rep = candidata
            break

    if request.method == "GET":
        reportes: list[dict[str, Any]] = []
        try:
            with connection.cursor() as cursor:
                mapa_obras: dict[Any, dict[str, Any]] = {}
                if _columnas_tabla_pg("obra"):
                    cursor.execute("SELECT * FROM obra;")
                    o_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        orec = dict(zip(o_cols, r))
                        oid = orec.get("id_obra") or orec.get("id")
                        mapa_obras[oid] = {
                            "nombre": orec.get("nombre") or orec.get("codigo") or f"Obra #{oid}",
                            "tipo": orec.get("tipo") or orec.get("tipo_obra") or "diagnóstico",
                        }

                mapa_usuarios: dict[Any, str] = {}
                if _columnas_tabla_pg("usuario"):
                    cursor.execute("SELECT * FROM usuario;")
                    u_cols = [c[0] for c in cursor.description] if cursor.description else []
                    for r in cursor.fetchall():
                        urec = dict(zip(u_cols, r))
                        uid = urec.get("id_usuario") or urec.get("id")
                        mapa_usuarios[uid] = (
                            f"{urec.get('nombres', '')} {urec.get('apellidos', '')}".strip()
                            or urec.get("nombre")
                            or f"Usuario #{uid}"
                        )

                if not tabla_rep:
                    cursor.execute(
                        """
                        CREATE TABLE IF NOT EXISTS reporte_tecnico (
                            id_reporte SERIAL PRIMARY KEY,
                            id_obra INTEGER NOT NULL,
                            id_usuario INTEGER NOT NULL,
                            fecha VARCHAR(50),
                            observaciones TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        );
                        """
                    )
                    tabla_rep = "reporte_tecnico"

                cols_rep = _columnas_tabla_pg(tabla_rep)
                pk_rep = (
                    "id_reporte"
                    if "id_reporte" in cols_rep
                    else ("id_diagnostico" if "id_diagnostico" in cols_rep else "id")
                )
                cursor.execute(f"SELECT * FROM {tabla_rep} ORDER BY {pk_rep} DESC;")
                rep_cols = [c[0] for c in cursor.description] if cursor.description else []
                for row in cursor.fetchall():
                    rec = dict(zip(rep_cols, row))
                    rid = rec.get(pk_rep)
                    oid = rec.get("id_obra")
                    uid = rec.get("id_usuario")
                    o_info = mapa_obras.get(oid, {})
                    reportes.append(
                        {
                            "id": rid,
                            "id_reporte": rid,
                            "id_obra": oid,
                            "obra_nombre": o_info.get("nombre", f"Obra #{oid}"),
                            "obra_tipo": o_info.get("tipo", "diagnóstico"),
                            "id_usuario": uid,
                            "usuario_nombre": mapa_usuarios.get(uid, "Responsable"),
                            "fecha": str(
                                rec.get("fecha") or rec.get("fecha_reporte") or rec.get("created_at") or ""
                            ),
                            "observaciones": (
                                rec.get("observaciones")
                                or rec.get("detalle")
                                or rec.get("diagnostico")
                                or ""
                            ),
                        }
                    )
        except Exception as exc:
            return JsonResponse({"reportes": [], "warning": str(exc)}, status=200)

        return JsonResponse({"reportes": reportes, "total": len(reportes)}, status=200)

    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido."}, status=400)

        id_obra = data.get("id_obra")
        if not id_obra:
            return JsonResponse({"error": "Debe seleccionar una obra."}, status=400)

        id_usr = int(data.get("id_usuario") or _resolver_id_usuario_despacho(request) or 1)
        fecha = sanitize_text_input(str(data.get("fecha") or "").strip())
        observaciones = sanitize_text_input(
            str(data.get("observaciones") or data.get("detalle") or "").strip()
        )
        if not observaciones:
            return JsonResponse({"error": "El detalle del diagnóstico es obligatorio."}, status=400)

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('app.id_usuario', %s, true);", [str(id_usr)])
                    if not tabla_rep:
                        cursor.execute(
                            """
                            CREATE TABLE IF NOT EXISTS reporte_tecnico (
                                id_reporte SERIAL PRIMARY KEY,
                                id_obra INTEGER NOT NULL,
                                id_usuario INTEGER NOT NULL,
                                fecha VARCHAR(50),
                                observaciones TEXT,
                                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                            );
                            """
                        )
                        tabla_rep = "reporte_tecnico"

                    cols_rep = _columnas_tabla_pg(tabla_rep)
                    pk_rep = (
                        "id_reporte"
                        if "id_reporte" in cols_rep
                        else ("id_diagnostico" if "id_diagnostico" in cols_rep else "id")
                    )
                    candidatos = {
                        "id_obra": int(id_obra),
                        "id_usuario": id_usr,
                        "fecha": fecha,
                        "fecha_reporte": fecha,
                        "observaciones": observaciones,
                        "detalle": observaciones,
                        "diagnostico": observaciones,
                    }
                    c_list = [k for k in candidatos if k in cols_rep]
                    v_list = [candidatos[k] for k in c_list]
                    cursor.execute(
                        f"INSERT INTO {tabla_rep} ({', '.join(c_list)}) VALUES ({', '.join(['%s']*len(c_list))}) RETURNING {pk_rep};",
                        v_list,
                    )
                    nuevo_id = cursor.fetchone()[0]
            return JsonResponse(
                {
                    "id": nuevo_id,
                    "id_reporte": nuevo_id,
                    "id_obra": int(id_obra),
                    "id_usuario": id_usr,
                    "fecha": fecha,
                    "observaciones": observaciones,
                },
                status=201,
            )
        except Exception as exc:
            return JsonResponse({"error": f"Error PostgreSQL al guardar diagnóstico: {exc}"}, status=500)

    return JsonResponse({"error": "Método no permitido."}, status=405)