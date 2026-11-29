----- TRIGGERS Y PERMISOS DE SEGURIDAD (POSTGRESQL / SUPABASE) -----
----- 1. TRIGGERS DE SOFT DELETE -----
DO $$
DECLARE
    t RECORD;
BEGIN
    FOR t IN
        SELECT * FROM (VALUES
            ('rol',       'id_rol'),
            ('categoria', 'id_categoria'),
            ('ubicacion', 'id_ubicacion'),
            ('cliente',   'id_cliente'),
            ('proveedor', 'id_proveedor'),
            ('usuario',   'id_usuario'),
            ('articulo',  'id_articulo'),
            ('obra',      'id_obra')
        ) AS v(tbl, pk)
    LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_soft_delete BEFORE DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION fn_soft_delete(%L)',
            t.tbl, t.tbl, t.pk
        );
    END LOOP;
END;
$$;
----- 2. TRIGGERS DE BLOQUEO DE ELIMINACIÓN FÍSICA EN DOCUMENTOS CONTABLES -----
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'factura', 'detalle_factura', 'despacho', 'detalle_despacho', 'merma', 'autorizacion'
    ]
    LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_no_delete BEFORE DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION fn_bloquear_delete()',
            t, t
        );
    END LOOP;
END;
$$;
----- 3. TRIGGERS Y PERMISOS DE BLINDAJE DEL CARDEX -----
REVOKE ALL ON cardex FROM PUBLIC, anon, authenticated;
GRANT SELECT ON cardex TO PUBLIC, authenticated;

CREATE TRIGGER trg_cardex_no_update_delete
    BEFORE UPDATE OR DELETE ON cardex
    FOR EACH ROW EXECUTE FUNCTION fn_cardex_inalterable();

CREATE TRIGGER trg_cardex_no_truncate
    BEFORE TRUNCATE ON cardex
    FOR EACH STATEMENT EXECUTE FUNCTION fn_cardex_inalterable();
----- 4. TRIGGERS DE AUTOMATIZACIÓN DE STOCK Y REGISTRO EN CARDEX -----
CREATE TRIGGER trg_articulo_alta_estado
    BEFORE INSERT ON articulo
    FOR EACH ROW EXECUTE FUNCTION fn_articulo_alta_estado();

CREATE TRIGGER trg_articulo_alta_cardex
    AFTER INSERT ON articulo
    FOR EACH ROW EXECUTE FUNCTION fn_articulo_alta_cardex();

CREATE TRIGGER trg_detalle_factura_cardex
    AFTER INSERT ON detalle_factura
    FOR EACH ROW EXECUTE FUNCTION fn_movimiento_compra();

CREATE TRIGGER trg_detalle_despacho_cardex
    AFTER INSERT ON detalle_despacho
    FOR EACH ROW EXECUTE FUNCTION fn_movimiento_despacho();

CREATE TRIGGER trg_merma_cardex
    AFTER INSERT ON merma
    FOR EACH ROW EXECUTE FUNCTION fn_movimiento_merma();

CREATE TRIGGER trg_detalle_factura_modificacion
    AFTER UPDATE OF id_articulo, cantidad, precio_unitario ON detalle_factura
    FOR EACH ROW EXECUTE FUNCTION fn_modificacion_compra();

CREATE TRIGGER trg_detalle_despacho_modificacion
    AFTER UPDATE OF id_articulo, cantidad ON detalle_despacho
    FOR EACH ROW WHEN (OLD.id_articulo IS DISTINCT FROM NEW.id_articulo OR OLD.cantidad IS DISTINCT FROM NEW.cantidad)
    EXECUTE FUNCTION fn_modificacion_despacho();

CREATE TRIGGER trg_despacho_anulacion
    AFTER UPDATE OF estado ON despacho
    FOR EACH ROW WHEN (OLD.estado IS DISTINCT FROM NEW.estado AND (NEW.estado = 'anulado' OR OLD.estado = 'anulado'))
    EXECUTE FUNCTION fn_despacho_anulacion();

CREATE TRIGGER trg_merma_modificacion
    AFTER UPDATE OF id_articulo, cantidad ON merma
    FOR EACH ROW WHEN (OLD.id_articulo IS DISTINCT FROM NEW.id_articulo OR OLD.cantidad IS DISTINCT FROM NEW.cantidad)
    EXECUTE FUNCTION fn_modificacion_merma();
----- 5. TRIGGERS DE CONTROL DE AUTORIZACIONES Y AUDITORÍA -----
DO $$
DECLARE
    t TEXT;
BEGIN
    ----- Todas las tablas del sistema (excepto cardex y autorizacion) exigen permiso para UPDATE -----
    FOREACH t IN ARRAY ARRAY[
        'rol', 'categoria', 'ubicacion', 'cliente', 'proveedor', 'usuario', 'articulo',
        'obra', 'detalle_obra', 'reporte', 'solicitud_articulo', 'detalle_solicitud',
        'merma', 'factura', 'detalle_factura', 'recepcion', 'despacho', 'detalle_despacho'
    ]
    LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_1_autorizacion BEFORE UPDATE ON %I
             FOR EACH ROW EXECUTE FUNCTION fn_exigir_autorizacion()',
            t, t
        );
    END LOOP;
    ----- Tablas operacionales sin movimientos de stock que admiten eliminación física, previa autorización -----
    FOREACH t IN ARRAY ARRAY[
        'detalle_obra', 'reporte', 'solicitud_articulo', 'detalle_solicitud', 'recepcion'
    ]
    LOOP
        EXECUTE format(
            'CREATE TRIGGER trg_%s_1_autorizacion_del BEFORE DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION fn_exigir_autorizacion()',
            t, t
        );
    END LOOP;
END;
$$;
----- (El prefijo '2_' asegura que este trigger se ejecute después de '1_autorizacion') -----
CREATE TRIGGER trg_articulo_2_cardex
    BEFORE UPDATE ON articulo
    FOR EACH ROW EXECUTE FUNCTION fn_articulo_auditar();

CREATE TRIGGER trg_autorizacion_insertar
    BEFORE INSERT ON autorizacion
    FOR EACH ROW EXECUTE FUNCTION fn_autorizacion_insertar();

CREATE TRIGGER trg_autorizacion_resolver
    BEFORE UPDATE ON autorizacion
    FOR EACH ROW EXECUTE FUNCTION fn_autorizacion_resolver();
----- TELEMETRÍA ESCÁNER -----
CREATE TRIGGER trg_telemetria_escaner_no_delete
    BEFORE DELETE ON telemetria_escaner
    FOR EACH ROW EXECUTE FUNCTION fn_bloquear_delete();

----- MODIFICACIONES -----
-- Sincroniza id_obra en Cardex si un administrador corrige la obra de un despacho existente
DROP TRIGGER IF EXISTS trg_despacho_cambio_obra ON despacho;

CREATE TRIGGER trg_despacho_cambio_obra
    AFTER UPDATE OF id_obra ON despacho
    FOR EACH ROW
    WHEN (OLD.id_obra IS DISTINCT FROM NEW.id_obra)
    EXECUTE FUNCTION fn_despacho_actualizar_obra_cardex();