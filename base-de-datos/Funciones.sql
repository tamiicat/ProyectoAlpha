----- FUNCIONES DE SEGURIDAD, INTEGRIDAD Y AUTOMATIZACIÓN -----
----- 1. SOFT DELETE -----
----- Intercepta cualquier DELETE en tablas maestras y lo convierte en UPDATE activo = FALSE -----
----- Impide desactivar categorías, ubicaciones, roles u obras con registros activos asociados -----
CREATE OR REPLACE FUNCTION fn_soft_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_id INT := (to_jsonb(OLD) ->> TG_ARGV[0])::INT;
BEGIN
    IF TG_TABLE_NAME = 'categoria' AND EXISTS (
        SELECT 1 FROM articulo WHERE id_categoria = v_id AND activo
    ) THEN
        RAISE EXCEPTION 'No se puede desactivar la categoría porque tiene artículos activos asociados.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF TG_TABLE_NAME = 'ubicacion' AND EXISTS (
        SELECT 1 FROM articulo WHERE id_ubicacion = v_id AND activo
    ) THEN
        RAISE EXCEPTION 'No se puede desactivar la ubicación porque tiene artículos activos asociados.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF TG_TABLE_NAME = 'rol' AND EXISTS (
        SELECT 1 FROM usuario WHERE id_rol = v_id AND activo
    ) THEN
        RAISE EXCEPTION 'No se puede desactivar el rol porque tiene usuarios activos asociados.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF TG_TABLE_NAME = 'obra' AND EXISTS (
        SELECT 1 FROM despacho WHERE id_obra = v_id AND estado <> 'anulado'
    ) THEN
        RAISE EXCEPTION 'No se puede desactivar la obra porque tiene despachos vigentes asociados.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    EXECUTE format(
        'UPDATE %I.%I SET activo = FALSE WHERE %I = $1 AND activo',
        TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_ARGV[0]
    ) USING v_id;

    RETURN NULL; -- Cancela el borrado físico
END;
$$;
----- 2. BLOQUEO DE ELIMINACIÓN EN DOCUMENTOS CON MOVIMIENTOS DE STOCK -----
----- Impide borrar evidencia contable; estos registros solo se corrigen con una modificación autorizada -----
CREATE OR REPLACE FUNCTION fn_bloquear_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'No se permite eliminar registros de la tabla %. Corrija el registro mediante una modificación autorizada.', TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$;
----- 3. BLINDAJE ABSOLUTO DEL CARDEX -----
CREATE OR REPLACE FUNCTION fn_cardex_inalterable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'El cardex es estrictamente inalterable: operación % no permitida.', TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$;
----- 4. FUNCIONES AUXILIARES (SECURITY DEFINER) -----
----- Devuelve los campos que difieren entre dos versiones de un registro -----
CREATE OR REPLACE FUNCTION fn_diff_json(p_old JSONB, p_new JSONB) RETURNS JSONB
LANGUAGE sql IMMUTABLE AS $$
    SELECT COALESCE(jsonb_object_agg(n.key, n.value), '{}'::jsonb)
      FROM jsonb_each(p_new) n
      LEFT JOIN jsonb_each(p_old) o USING (key)
     WHERE n.value IS DISTINCT FROM o.value;
$$;
----- Suma (o resta) stock a un artículo, sincroniza su estado y devuelve el stock resultante -----
CREATE OR REPLACE FUNCTION fn_ajustar_stock(p_articulo INT, p_delta INT) RETURNS INT
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_stock INT;
BEGIN
    UPDATE articulo
       SET stock_actual = stock_actual + p_delta,
           estado       = CASE WHEN (stock_actual + p_delta) = 0
                               THEN 'sin stock'::estado_articulo
                               ELSE 'en bodega'::estado_articulo END
     WHERE id_articulo  = p_articulo
    RETURNING stock_actual INTO v_stock;

    RETURN v_stock;
END;
$$;
----- Inserta un movimiento en el Cardex y, si hay una autorización en uso, la vincula al movimiento -----
CREATE OR REPLACE FUNCTION fn_cardex_registrar(
    p_articulo INT, p_usuario INT, p_tipo tipo_movimiento, p_cantidad INT, p_stock INT,
    p_costo NUMERIC, p_det_factura INT, p_det_despacho INT, p_merma INT
) RETURNS INT
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_mov INT;
    v_aut INT := NULLIF(current_setting('app.aut_actual', TRUE), '')::INT;
BEGIN
    INSERT INTO cardex (id_articulo, id_usuario, id_detalle_factura, id_detalle_despacho, id_merma,
                        tipo, cantidad, stock_resultante, costo_unitario)
    VALUES (p_articulo, p_usuario, p_det_factura, p_det_despacho, p_merma,
            p_tipo, p_cantidad, p_stock, p_costo)
    RETURNING id_movimiento INTO v_mov;

    IF v_aut IS NOT NULL THEN
        UPDATE autorizacion
           SET id_movimiento = v_mov
         WHERE id_autorizacion = v_aut
           AND id_solicitante  = p_usuario
           AND ejecutada
           AND id_movimiento IS NULL;
    END IF;

    RETURN v_mov;
END;
$$;
----- 5. AUTOMATIZACIÓN DE STOCK Y REGISTRO EN CARDEX (SECURITY DEFINER) -----
----- 5.0. estado inicial y registro en Cardex si nace con stock > 0 -----
CREATE OR REPLACE FUNCTION fn_articulo_alta_estado() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.estado := CASE WHEN NEW.stock_actual = 0
                       THEN 'sin stock'::estado_articulo
                       ELSE 'en bodega'::estado_articulo END;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION fn_articulo_alta_cardex() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
BEGIN
    IF NEW.stock_actual > 0 THEN
        IF v_usuario IS NULL THEN
            RAISE EXCEPTION 'No se indicó el usuario de la sesión (app.id_usuario).'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ingreso', NEW.stock_actual,
                                    NEW.stock_actual, NEW.precio, NULL, NULL, NULL);
    END IF;
    RETURN NEW;
END;
$$;
----- 5.1. Compras: Al insertar en detalle_factura, suma stock y registra 'ingreso' en Cardex -----
CREATE OR REPLACE FUNCTION fn_movimiento_compra() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario     INT;
    v_nuevo_stock INT;
BEGIN
    SELECT id_usuario INTO v_usuario FROM factura WHERE id_factura = NEW.id_factura;

    v_nuevo_stock := fn_ajustar_stock(NEW.id_articulo, NEW.cantidad);

    PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ingreso', NEW.cantidad, v_nuevo_stock,
                                NEW.precio_unitario, NEW.id_detalle, NULL, NULL);

    RETURN NEW;
END;
$$;
----- 5.2. Despachos: Al insertar en detalle_despacho, resta stock y registra 'salida' en Cardex -----
CREATE OR REPLACE FUNCTION fn_movimiento_despacho() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario     INT;
    v_estado      estado_despacho;
    v_nuevo_stock INT;
BEGIN
    SELECT id_usuario, estado INTO v_usuario, v_estado FROM despacho WHERE id_despacho = NEW.id_despacho;

    IF v_estado = 'anulado' THEN
        RAISE EXCEPTION 'No se pueden agregar ítems a un despacho anulado.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    v_nuevo_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);

    PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'salida', NEW.cantidad, v_nuevo_stock,
                                NULL, NULL, NEW.id_detalle, NULL);

    RETURN NEW;
END;
$$;
----- 5.3. Mermas: Al insertar en merma, resta stock y registra 'merma' en Cardex -----
CREATE OR REPLACE FUNCTION fn_movimiento_merma() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_nuevo_stock INT;
BEGIN
    v_nuevo_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);

    PERFORM fn_cardex_registrar(NEW.id_articulo, NEW.id_usuario, 'merma', NEW.cantidad, v_nuevo_stock,
                                NULL, NULL, NULL, NEW.id_merma);

    RETURN NEW;
END;
$$;
----- 5.4. Correcciones autorizadas: modificar un documento de movimiento reajusta el stock y deja huella en Cardex -----
----- Compras: cambiar cantidad, artículo o precio de un ítem de factura -----
CREATE OR REPLACE FUNCTION fn_modificacion_compra() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
BEGIN
    IF NEW.id_articulo = OLD.id_articulo THEN
        IF NEW.cantidad <> OLD.cantidad THEN
            v_stock := fn_ajustar_stock(NEW.id_articulo, NEW.cantidad - OLD.cantidad);
            PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ajuste', NEW.cantidad - OLD.cantidad,
                                        v_stock, NEW.precio_unitario, NEW.id_detalle, NULL, NULL);
        ELSIF NEW.precio_unitario <> OLD.precio_unitario THEN
            SELECT stock_actual INTO v_stock FROM articulo WHERE id_articulo = NEW.id_articulo;
            PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'modificacion', 0,
                                        v_stock, NEW.precio_unitario, NEW.id_detalle, NULL, NULL);
        END IF;
    ELSE
        v_stock := fn_ajustar_stock(OLD.id_articulo, -OLD.cantidad);
        PERFORM fn_cardex_registrar(OLD.id_articulo, v_usuario, 'ajuste', -OLD.cantidad,
                                    v_stock, OLD.precio_unitario, NEW.id_detalle, NULL, NULL);
        v_stock := fn_ajustar_stock(NEW.id_articulo, NEW.cantidad);
        PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ajuste', NEW.cantidad,
                                    v_stock, NEW.precio_unitario, NEW.id_detalle, NULL, NULL);
    END IF;
    RETURN NULL;
END;
$$;
----- Despachos: cambiar cantidad o artículo de un ítem despachado -----
CREATE OR REPLACE FUNCTION fn_modificacion_despacho() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
BEGIN
    IF EXISTS (SELECT 1 FROM despacho WHERE id_despacho = NEW.id_despacho AND estado = 'anulado') THEN
        RAISE EXCEPTION 'No se pueden modificar ítems de un despacho anulado.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF NEW.id_articulo = OLD.id_articulo THEN
        v_stock := fn_ajustar_stock(NEW.id_articulo, OLD.cantidad - NEW.cantidad);
        PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ajuste', OLD.cantidad - NEW.cantidad,
                                    v_stock, NULL, NULL, NEW.id_detalle, NULL);
    ELSE
        v_stock := fn_ajustar_stock(OLD.id_articulo, OLD.cantidad);
        PERFORM fn_cardex_registrar(OLD.id_articulo, v_usuario, 'ajuste', OLD.cantidad,
                                    v_stock, NULL, NULL, NEW.id_detalle, NULL);
        v_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);
        PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ajuste', -NEW.cantidad,
                                    v_stock, NULL, NULL, NEW.id_detalle, NULL);
    END IF;
    RETURN NULL;
END;
$$;
----- Anulación de despacho: devuelve al stock todos los ítems y no permite reactivarlo -----
CREATE OR REPLACE FUNCTION fn_despacho_anulacion() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
    r         RECORD;
BEGIN
    IF OLD.estado = 'anulado' THEN
        RAISE EXCEPTION 'Un despacho anulado no puede reactivarse.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    FOR r IN SELECT id_detalle, id_articulo, cantidad FROM detalle_despacho WHERE id_despacho = NEW.id_despacho
    LOOP
        v_stock := fn_ajustar_stock(r.id_articulo, r.cantidad);
        PERFORM fn_cardex_registrar(r.id_articulo, v_usuario, 'ajuste', r.cantidad,
                                    v_stock, NULL, NULL, r.id_detalle, NULL);
    END LOOP;
    RETURN NULL;
END;
$$;
----- Mermas: cambiar cantidad o artículo de una merma registrada -----
CREATE OR REPLACE FUNCTION fn_modificacion_merma() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
BEGIN
    IF NEW.id_articulo = OLD.id_articulo THEN
        v_stock := fn_ajustar_stock(NEW.id_articulo, OLD.cantidad - NEW.cantidad);
        PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ajuste', OLD.cantidad - NEW.cantidad,
                                    v_stock, NULL, NULL, NULL, NEW.id_merma);
    ELSE
        v_stock := fn_ajustar_stock(OLD.id_articulo, OLD.cantidad);
        PERFORM fn_cardex_registrar(OLD.id_articulo, v_usuario, 'ajuste', OLD.cantidad,
                                    v_stock, NULL, NULL, NULL, NEW.id_merma);
        v_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);
        PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, 'ajuste', -NEW.cantidad,
                                    v_stock, NULL, NULL, NULL, NEW.id_merma);
    END IF;
    RETURN NULL;
END;
$$;
----- 6. CONTROL DE AUTORIZACIONES SOBRE TODAS LAS TABLAS (EXCEPTO CARDEX) -----
----- 6.1. Exige permiso de Administrador o autorización aprobada al modificar/eliminar cualquier registro -----
CREATE OR REPLACE FUNCTION fn_exigir_autorizacion() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario  INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_exento   BOOLEAN;
    v_accion   accion_autorizacion;
    v_aut_id   INT;
    v_datos    JSONB;
    v_cambios  JSONB;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        v_cambios := fn_diff_json(to_jsonb(OLD), to_jsonb(NEW));
        ----- Sin cambios reales no hay nada que autorizar -----
        IF v_cambios = '{}'::jsonb THEN
            RETURN NEW;
        END IF;
        ----- Único cambio interno permitido sin autorización: stock/estado de un artículo movido por triggers -----
        IF TG_TABLE_NAME = 'articulo'
           AND pg_trigger_depth() > 1
           AND (v_cambios - 'stock_actual' - 'estado') = '{}'::jsonb THEN
            RETURN NEW;
        END IF;

        v_accion := CASE WHEN to_jsonb(OLD) ->> 'activo' = 'true' AND to_jsonb(NEW) ->> 'activo' = 'false'
                         THEN 'eliminar' ELSE 'modificar' END;

        IF v_accion = 'eliminar' AND (v_cambios - 'activo') <> '{}'::jsonb THEN
            RAISE EXCEPTION 'La baja de un registro no puede combinarse con otras modificaciones.'
                USING ERRCODE = 'restrict_violation';
        END IF;
    ELSE
        v_accion := 'eliminar';
    END IF;
    ----- Exige que el backend identifique al usuario logueado mediante SET LOCAL app.id_usuario = 'ID' -----
    IF v_usuario IS NULL THEN
        RAISE EXCEPTION 'No se indicó el usuario de la sesión (app.id_usuario).'
            USING ERRCODE = 'insufficient_privilege';
    END IF;

    SELECT r.exento_autorizacion INTO v_exento
      FROM usuario u JOIN rol r USING (id_rol)
     WHERE u.id_usuario = v_usuario AND u.activo;
    ----- Si el rol NO está exento (no es Administrador), exige solicitud aprobada -----
    IF NOT COALESCE(v_exento, FALSE) THEN
        SELECT id_autorizacion, datos_propuestos INTO v_aut_id, v_datos
          FROM autorizacion
         WHERE tabla_afectada = TG_TABLE_NAME
           AND id_solicitante = v_usuario
           AND accion         = v_accion
           AND estado         = 'aprobada'
           AND NOT ejecutada
           AND (
               TG_OP = 'DELETE'
               OR v_accion = 'eliminar'
               OR (datos_propuestos IS NOT NULL AND (datos_propuestos @> v_cambios))
           )
         ORDER BY id_autorizacion
         LIMIT 1
         FOR UPDATE;

        IF v_aut_id IS NULL THEN
            RAISE EXCEPTION 'Para % este registro de % se requiere una autorización aprobada de un administrador con los valores exactos.', v_accion, TG_TABLE_NAME
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        ----- Marca la autorización como usada; el Cardex la vincula al movimiento que se genere -----
        UPDATE autorizacion SET ejecutada = TRUE WHERE id_autorizacion = v_aut_id;
        PERFORM set_config('app.aut_actual', v_aut_id::TEXT, TRUE);
    ELSE
        PERFORM set_config('app.aut_actual', '', TRUE);
    END IF;

    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$;
----- 6.2. Deja huella en el Cardex cuando un artículo se modifica o se da de baja directamente -----
CREATE OR REPLACE FUNCTION fn_articulo_auditar() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario  INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_cambios  JSONB := fn_diff_json(to_jsonb(OLD), to_jsonb(NEW));
    v_tipo_mov tipo_movimiento;
BEGIN
    IF v_cambios = '{}'::jsonb THEN
        RETURN NEW;
    END IF;
    ----- Cambios internos de stock/estado ya fueron registrados por el trigger de compra/despacho/merma -----
    IF pg_trigger_depth() > 1 AND (v_cambios - 'stock_actual' - 'estado') = '{}'::jsonb THEN
        RETURN NEW;
    END IF;

    IF v_usuario IS NULL THEN
        RAISE EXCEPTION 'No se indicó el usuario de la sesión (app.id_usuario).'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    ----- Clasifica el tipo de movimiento para auditoría en el Cardex -----
    IF OLD.activo AND NOT NEW.activo THEN
        v_tipo_mov := 'eliminacion';
    ELSIF NEW.stock_actual <> OLD.stock_actual THEN
        v_tipo_mov := 'ajuste';
    ELSE
        v_tipo_mov := 'modificacion';
    END IF;
    ----- Sincroniza automáticamente el estado según el stock resultante -----
    NEW.estado := CASE WHEN NEW.stock_actual = 0
                       THEN 'sin stock'::estado_articulo
                       ELSE 'en bodega'::estado_articulo END;
    ----- Registra el cambio en el Cardex inalterable -----
    PERFORM fn_cardex_registrar(NEW.id_articulo, v_usuario, v_tipo_mov, NEW.stock_actual - OLD.stock_actual,
                                NEW.stock_actual, NEW.precio, NULL, NULL, NULL);

    RETURN NEW;
END;
$$;
----- 6.3. Las solicitudes nacen siempre pendientes y a nombre del usuario de la sesión -----
CREATE OR REPLACE FUNCTION fn_autorizacion_insertar() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_sesion INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
BEGIN
    IF v_sesion IS NULL OR v_sesion <> NEW.id_solicitante THEN
        RAISE EXCEPTION 'El solicitante debe ser el usuario de la sesión (app.id_usuario).'
            USING ERRCODE = 'insufficient_privilege';
    END IF;

    IF NEW.estado <> 'pendiente' OR NEW.ejecutada OR NEW.id_autorizador IS NOT NULL
       OR NEW.fecha_resolucion IS NOT NULL OR NEW.id_movimiento IS NOT NULL THEN
        RAISE EXCEPTION 'Una solicitud nueva debe crearse pendiente, sin autorizador ni ejecución.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$;
----- 6.4. Valida que solo usuarios con permiso puedan aprobar/rechazar solicitudes -----
CREATE OR REPLACE FUNCTION fn_autorizacion_resolver() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_sesion INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
BEGIN
    ----- Una vez en revisión o resuelta, el contenido de la solicitud queda congelado -----
    IF (OLD.estado <> 'pendiente' OR NEW.estado <> 'pendiente')
       AND (NEW.tabla_afectada, NEW.id_solicitante, NEW.accion, NEW.motivo,
            NEW.justificacion, NEW.datos_propuestos, NEW.fecha_solicitud)
           IS DISTINCT FROM
           (OLD.tabla_afectada, OLD.id_solicitante, OLD.accion, OLD.motivo,
            OLD.justificacion, OLD.datos_propuestos, OLD.fecha_solicitud) THEN
        RAISE EXCEPTION 'El contenido de una solicitud resuelta no puede modificarse.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF OLD.ejecutada AND NOT NEW.ejecutada THEN
        RAISE EXCEPTION 'Una autorización ejecutada no puede reabrirse.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF OLD.id_movimiento IS NOT NULL AND NEW.id_movimiento IS DISTINCT FROM OLD.id_movimiento THEN
        RAISE EXCEPTION 'El movimiento vinculado no puede cambiarse.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF OLD.estado = 'pendiente' AND NEW.estado <> 'pendiente' THEN
        IF NEW.ejecutada THEN
            RAISE EXCEPTION 'Una solicitud no puede resolverse y ejecutarse a la vez.'
                USING ERRCODE = 'restrict_violation';
        END IF;

        IF v_sesion IS NULL OR v_sesion <> NEW.id_autorizador THEN
            RAISE EXCEPTION 'El autorizador debe ser el usuario de la sesión (app.id_usuario).'
                USING ERRCODE = 'insufficient_privilege';
        END IF;

        IF NOT EXISTS (
            SELECT 1 FROM usuario u JOIN rol r USING (id_rol)
             WHERE u.id_usuario = NEW.id_autorizador AND u.activo AND r.puede_autorizar
        ) THEN
            RAISE EXCEPTION 'El usuario % no tiene permiso para autorizar.', NEW.id_autorizador
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        NEW.fecha_resolucion := CURRENT_DATE;

    ELSIF OLD.estado <> 'pendiente'
          AND (NEW.estado <> OLD.estado
               OR NEW.id_autorizador IS DISTINCT FROM OLD.id_autorizador
               OR NEW.fecha_resolucion IS DISTINCT FROM OLD.fecha_resolucion) THEN
        RAISE EXCEPTION 'La solicitud ya fue resuelta y no puede cambiarse.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$;

----- MODIFICACIONES -----
-- Eliminar firma antigua de 9 parámetros para evitar funciones sobrecargadas
DROP FUNCTION IF EXISTS fn_cardex_registrar(INT, INT, tipo_movimiento, INT, INT, NUMERIC, INT, INT, INT);

-- Función central de registro en Cardex con soporte para id_obra
CREATE OR REPLACE FUNCTION fn_cardex_registrar(
    p_articulo     INT,
    p_usuario      INT,
    p_tipo         tipo_movimiento,
    p_cantidad     INT,
    p_stock        INT,
    p_costo        NUMERIC,
    p_det_factura  INT,
    p_det_despacho INT,
    p_merma        INT,
    p_obra         INT DEFAULT NULL
) RETURNS INT
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_mov INT;
    v_aut INT := NULLIF(current_setting('app.aut_actual', TRUE), '')::INT;
BEGIN
    INSERT INTO cardex (
        id_articulo, id_usuario, id_detalle_factura, id_detalle_despacho, id_merma, id_obra,
        tipo, cantidad, stock_resultante, costo_unitario
    )
    VALUES (
        p_articulo, p_usuario, p_det_factura, p_det_despacho, p_merma, p_obra,
        p_tipo, p_cantidad, p_stock, p_costo
    )
    RETURNING id_movimiento INTO v_mov;

    IF v_aut IS NOT NULL THEN
        UPDATE autorizacion
           SET id_movimiento = v_mov
         WHERE id_autorizacion = v_aut
           AND id_solicitante  = p_usuario
           AND ejecutada
           AND id_movimiento IS NULL;
    END IF;

    RETURN v_mov;
END;
$$;

-- Alta de artículo con stock inicial > 0
CREATE OR REPLACE FUNCTION fn_articulo_alta_cardex() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
BEGIN
    IF NEW.stock_actual > 0 THEN
        IF v_usuario IS NULL THEN
            RAISE EXCEPTION 'No se indicó el usuario de la sesión (app.id_usuario).'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        PERFORM fn_cardex_registrar(
            NEW.id_articulo, v_usuario, 'ingreso', NEW.stock_actual,
            NEW.stock_actual, NEW.precio, NULL, NULL, NULL, NULL
        );
    END IF;
    RETURN NEW;
END;
$$;

-- Compras (detalle_factura)
CREATE OR REPLACE FUNCTION fn_movimiento_compra() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario     INT;
    v_nuevo_stock INT;
BEGIN
    SELECT id_usuario INTO v_usuario FROM factura WHERE id_factura = NEW.id_factura;

    v_nuevo_stock := fn_ajustar_stock(NEW.id_articulo, NEW.cantidad);

    PERFORM fn_cardex_registrar(
        NEW.id_articulo, v_usuario, 'ingreso', NEW.cantidad, v_nuevo_stock,
        NEW.precio_unitario, NEW.id_detalle, NULL, NULL, NULL
    );

    RETURN NEW;
END;
$$;

-- Despachos (detalle_despacho -> captura y envía id_obra al Cardex)
CREATE OR REPLACE FUNCTION fn_movimiento_despacho() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario     INT;
    v_obra        INT;
    v_estado      estado_despacho;
    v_nuevo_stock INT;
BEGIN
    SELECT id_usuario, id_obra, estado
      INTO v_usuario, v_obra, v_estado
      FROM despacho
     WHERE id_despacho = NEW.id_despacho;

    IF v_estado = 'anulado' THEN
        RAISE EXCEPTION 'No se pueden agregar ítems a un despacho anulado.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    v_nuevo_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);

    PERFORM fn_cardex_registrar(
        NEW.id_articulo, v_usuario, 'salida', NEW.cantidad, v_nuevo_stock,
        NULL, NULL, NEW.id_detalle, NULL, v_obra
    );

    RETURN NEW;
END;
$$;

-- Mermas (merma)
CREATE OR REPLACE FUNCTION fn_movimiento_merma() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_nuevo_stock INT;
BEGIN
    v_nuevo_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);

    PERFORM fn_cardex_registrar(
        NEW.id_articulo, NEW.id_usuario, 'merma', NEW.cantidad, v_nuevo_stock,
        NULL, NULL, NULL, NEW.id_merma, NULL
    );

    RETURN NEW;
END;
$$;

-- Modificación de compras (detalle_factura)
CREATE OR REPLACE FUNCTION fn_modificacion_compra() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
BEGIN
    IF NEW.id_articulo = OLD.id_articulo THEN
        IF NEW.cantidad <> OLD.cantidad THEN
            v_stock := fn_ajustar_stock(NEW.id_articulo, NEW.cantidad - OLD.cantidad);
            PERFORM fn_cardex_registrar(
                NEW.id_articulo, v_usuario, 'ajuste', NEW.cantidad - OLD.cantidad,
                v_stock, NEW.precio_unitario, NEW.id_detalle, NULL, NULL, NULL
            );
        ELSIF NEW.precio_unitario <> OLD.precio_unitario THEN
            SELECT stock_actual INTO v_stock FROM articulo WHERE id_articulo = NEW.id_articulo;
            PERFORM fn_cardex_registrar(
                NEW.id_articulo, v_usuario, 'modificacion', 0,
                v_stock, NEW.precio_unitario, NEW.id_detalle, NULL, NULL, NULL
            );
        END IF;
    ELSE
        v_stock := fn_ajustar_stock(OLD.id_articulo, -OLD.cantidad);
        PERFORM fn_cardex_registrar(
            OLD.id_articulo, v_usuario, 'ajuste', -OLD.cantidad,
            v_stock, OLD.precio_unitario, NEW.id_detalle, NULL, NULL, NULL
        );
        v_stock := fn_ajustar_stock(NEW.id_articulo, NEW.cantidad);
        PERFORM fn_cardex_registrar(
            NEW.id_articulo, v_usuario, 'ajuste', NEW.cantidad,
            v_stock, NEW.precio_unitario, NEW.id_detalle, NULL, NULL, NULL
        );
    END IF;
    RETURN NULL;
END;
$$;

-- Modificación de despachos (detalle_despacho -> conserva id_obra en Cardex)
CREATE OR REPLACE FUNCTION fn_modificacion_despacho() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_obra    INT;
    v_estado  estado_despacho;
    v_stock   INT;
BEGIN
    SELECT id_obra, estado
      INTO v_obra, v_estado
      FROM despacho
     WHERE id_despacho = NEW.id_despacho;

    IF v_estado = 'anulado' THEN
        RAISE EXCEPTION 'No se pueden modificar ítems de un despacho anulado.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF NEW.id_articulo = OLD.id_articulo THEN
        v_stock := fn_ajustar_stock(NEW.id_articulo, OLD.cantidad - NEW.cantidad);
        PERFORM fn_cardex_registrar(
            NEW.id_articulo, v_usuario, 'ajuste', OLD.cantidad - NEW.cantidad,
            v_stock, NULL, NULL, NEW.id_detalle, NULL, v_obra
        );
    ELSE
        v_stock := fn_ajustar_stock(OLD.id_articulo, OLD.cantidad);
        PERFORM fn_cardex_registrar(
            OLD.id_articulo, v_usuario, 'ajuste', OLD.cantidad,
            v_stock, NULL, NULL, NEW.id_detalle, NULL, v_obra
        );
        v_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);
        PERFORM fn_cardex_registrar(
            NEW.id_articulo, v_usuario, 'ajuste', -NEW.cantidad,
            v_stock, NULL, NULL, NEW.id_detalle, NULL, v_obra
        );
    END IF;
    RETURN NULL;
END;
$$;

-- Anulación de despacho (despacho -> conserva NEW.id_obra en Cardex)
CREATE OR REPLACE FUNCTION fn_despacho_anulacion() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
    r         RECORD;
BEGIN
    IF OLD.estado = 'anulado' THEN
        RAISE EXCEPTION 'Un despacho anulado no puede reactivarse.'
            USING ERRCODE = 'restrict_violation';
    END IF;

    FOR r IN SELECT id_detalle, id_articulo, cantidad FROM detalle_despacho WHERE id_despacho = NEW.id_despacho
    LOOP
        v_stock := fn_ajustar_stock(r.id_articulo, r.cantidad);
        PERFORM fn_cardex_registrar(
            r.id_articulo, v_usuario, 'ajuste', r.cantidad,
            v_stock, NULL, NULL, r.id_detalle, NULL, NEW.id_obra
        );
    END LOOP;
    RETURN NULL;
END;
$$;

-- Modificación de mermas
CREATE OR REPLACE FUNCTION fn_modificacion_merma() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_stock   INT;
BEGIN
    IF NEW.id_articulo = OLD.id_articulo THEN
        v_stock := fn_ajustar_stock(NEW.id_articulo, OLD.cantidad - NEW.cantidad);
        PERFORM fn_cardex_registrar(
            NEW.id_articulo, v_usuario, 'ajuste', OLD.cantidad - NEW.cantidad,
            v_stock, NULL, NULL, NULL, NEW.id_merma, NULL
        );
    ELSE
        v_stock := fn_ajustar_stock(OLD.id_articulo, OLD.cantidad);
        PERFORM fn_cardex_registrar(
            OLD.id_articulo, v_usuario, 'ajuste', OLD.cantidad,
            v_stock, NULL, NULL, NULL, NEW.id_merma, NULL
        );
        v_stock := fn_ajustar_stock(NEW.id_articulo, -NEW.cantidad);
        PERFORM fn_cardex_registrar(
            NEW.id_articulo, v_usuario, 'ajuste', -NEW.cantidad,
            v_stock, NULL, NULL, NULL, NEW.id_merma, NULL
        );
    END IF;
    RETURN NULL;
END;
$$;

-- Auditoría directa sobre artículo (articulo)
CREATE OR REPLACE FUNCTION fn_articulo_auditar() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
DECLARE
    v_usuario  INT := NULLIF(current_setting('app.id_usuario', TRUE), '')::INT;
    v_cambios  JSONB := fn_diff_json(to_jsonb(OLD), to_jsonb(NEW));
    v_tipo_mov tipo_movimiento;
BEGIN
    IF v_cambios = '{}'::jsonb THEN
        RETURN NEW;
    END IF;

    IF pg_trigger_depth() > 1 AND (v_cambios - 'stock_actual' - 'estado') = '{}'::jsonb THEN
        RETURN NEW;
    END IF;

    IF v_usuario IS NULL THEN
        RAISE EXCEPTION 'No se indicó el usuario de la sesión (app.id_usuario).'
            USING ERRCODE = 'insufficient_privilege';
    END IF;

    IF OLD.activo AND NOT NEW.activo THEN
        v_tipo_mov := 'eliminacion';
    ELSIF NEW.stock_actual <> OLD.stock_actual THEN
        v_tipo_mov := 'ajuste';
    ELSE
        v_tipo_mov := 'modificacion';
    END IF;

    NEW.estado := CASE WHEN NEW.stock_actual = 0
                       THEN 'sin stock'::estado_articulo
                       ELSE 'en bodega'::estado_articulo END;

    PERFORM fn_cardex_registrar(
        NEW.id_articulo, v_usuario, v_tipo_mov, NEW.stock_actual - OLD.stock_actual,
        NEW.stock_actual, NEW.precio, NULL, NULL, NULL, NULL
    );

    RETURN NEW;
END;
$$;

-- Función auxiliar para sincronizar id_obra si se edita un despacho emitido
CREATE OR REPLACE FUNCTION fn_despacho_actualizar_obra_cardex() RETURNS trigger
SECURITY DEFINER SET search_path = public
LANGUAGE plpgsql AS $$
BEGIN
    ALTER TABLE cardex DISABLE TRIGGER trg_cardex_no_update_delete;

    UPDATE cardex c
       SET id_obra = NEW.id_obra
      FROM detalle_despacho dd
     WHERE dd.id_despacho = NEW.id_despacho
       AND c.id_detalle_despacho = dd.id_detalle;

    ALTER TABLE cardex ENABLE TRIGGER trg_cardex_no_update_delete;
    RETURN NULL;
EXCEPTION WHEN OTHERS THEN
    ALTER TABLE cardex ENABLE TRIGGER trg_cardex_no_update_delete;
    RAISE;
END;
$$;