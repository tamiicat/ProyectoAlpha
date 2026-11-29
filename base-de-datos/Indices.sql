----- ÍNDICES DE UNICIDAD PARCIAL Y RENDIMIENTO (FYAG) -----

----- 1. UNICIDAD PARCIAL EN AUTORIZACIONES PENDIENTES -----
----- Evita duplicar solicitudes pendientes del mismo usuario sobre la misma tabla y acción -----
CREATE UNIQUE INDEX uq_autorizacion_pendiente
ON autorizacion (tabla_afectada, id_solicitante, accion)
WHERE estado = 'pendiente';
----- 2. UNICIDAD ENTRE REGISTROS ACTIVOS -----
----- Permite reutilizar RUT, correos, códigos o nombres tras una baja lógica (activo = FALSE) -----
CREATE UNIQUE INDEX uq_rol_nombre       ON rol (nombre)                              WHERE activo;
CREATE UNIQUE INDEX uq_cliente_rut      ON cliente (rut)                             WHERE activo;
CREATE UNIQUE INDEX uq_proveedor_rut    ON proveedor (rut)                           WHERE activo;
CREATE UNIQUE INDEX uq_usuario_rut      ON usuario (rut)                             WHERE activo;
CREATE UNIQUE INDEX uq_usuario_correo   ON usuario (correo_electronico)              WHERE activo;
CREATE UNIQUE INDEX uq_usuario_usuario  ON usuario (usuario)                         WHERE activo;
CREATE UNIQUE INDEX uq_articulo_codigo  ON articulo (codigo_de_barras)               WHERE activo;
CREATE UNIQUE INDEX uq_categoria_nombre ON categoria (nombre)                        WHERE activo;
CREATE UNIQUE INDEX uq_ubicacion_nombre ON ubicacion (bodega, COALESCE(detalle, '')) WHERE activo;
----- 3. ÍNDICES COMPUESTOS PARA CONSULTAS FRECUENTES Y FILTROS -----
CREATE INDEX idx_cardex_articulo_fecha  ON cardex (id_articulo, fecha);
CREATE INDEX idx_articulo_activos       ON articulo (id_categoria, id_ubicacion)     WHERE activo;
CREATE INDEX idx_obra_estado_activas    ON obra (estado, fecha_inicio)               WHERE activo;
CREATE INDEX idx_despacho_estado        ON despacho (estado, fecha_despacho);
----- 4. ÍNDICES SOBRE CLAVES FORÁNEAS -----
----- Usuarios -----
CREATE INDEX idx_usuario_rol                ON usuario (id_rol);
----- Obras y operaciones en terreno -----
CREATE INDEX idx_obra_usuario               ON obra (id_usuario);
CREATE INDEX idx_obra_cliente               ON obra (id_cliente);
CREATE INDEX idx_detalle_obra_obra          ON detalle_obra (id_obra);
CREATE INDEX idx_reporte_obra               ON reporte (id_obra);
CREATE INDEX idx_reporte_usuario            ON reporte (id_usuario);
CREATE INDEX idx_solicitud_usuario          ON solicitud_articulo (id_usuario);
CREATE INDEX idx_solicitud_obra             ON solicitud_articulo (id_obra);
----- (id_solicitud, id_articulo) ya tiene índice por uq_solicitud_articulo, se indexa id_articulo para búsquedas inversas
CREATE INDEX idx_detalle_solicitud_art      ON detalle_solicitud (id_articulo);
----- Movimientos de inventario (Mermas, Compras y Despachos) -----
CREATE INDEX idx_merma_articulo             ON merma (id_articulo);
CREATE INDEX idx_merma_usuario              ON merma (id_usuario);
----- factura(id_proveedor) ya queda cubierto por el prefijo de uq_factura_proveedor (id_proveedor, numero) -----
CREATE INDEX idx_factura_usuario            ON factura (id_usuario);
CREATE INDEX idx_factura_ubicacion          ON factura (id_ubicacion);
CREATE INDEX idx_detalle_factura_factura    ON detalle_factura (id_factura);
CREATE INDEX idx_detalle_factura_art        ON detalle_factura (id_articulo);
CREATE INDEX idx_recepcion_factura          ON recepcion (id_factura);
CREATE INDEX idx_recepcion_usuario          ON recepcion (id_usuario);
CREATE INDEX idx_despacho_cliente           ON despacho (id_cliente);
CREATE INDEX idx_despacho_usuario           ON despacho (id_usuario);
CREATE INDEX idx_despacho_obra              ON despacho (id_obra)                   WHERE id_obra IS NOT NULL;
CREATE INDEX idx_detalle_despacho_desp      ON detalle_despacho (id_despacho);
CREATE INDEX idx_detalle_despacho_art       ON detalle_despacho (id_articulo);
----- Auditoría (Cardex) y Autorizaciones -----
CREATE INDEX idx_cardex_obra ON cardex (id_obra) WHERE id_obra IS NOT NULL;
CREATE INDEX idx_cardex_usuario             ON cardex (id_usuario);
CREATE INDEX idx_cardex_det_factura         ON cardex (id_detalle_factura)         WHERE id_detalle_factura  IS NOT NULL;
CREATE INDEX idx_cardex_det_despacho        ON cardex (id_detalle_despacho)        WHERE id_detalle_despacho IS NOT NULL;
CREATE INDEX idx_cardex_merma               ON cardex (id_merma)                   WHERE id_merma            IS NOT NULL;
CREATE INDEX idx_autorizacion_solicitante   ON autorizacion (id_solicitante);
CREATE INDEX idx_autorizacion_autorizador   ON autorizacion (id_autorizador)       WHERE id_autorizador      IS NOT NULL;
CREATE INDEX idx_autorizacion_movimiento    ON autorizacion (id_movimiento)        WHERE id_movimiento       IS NOT NULL;
----- Telemetría -----
CREATE INDEX idx_telemetria_usuario_fecha  ON telemetria_escaner (id_usuario, fecha_escaneo DESC);
CREATE INDEX idx_telemetria_articulo_fecha ON telemetria_escaner (id_articulo, fecha_escaneo DESC) WHERE id_articulo IS NOT NULL;
CREATE INDEX idx_telemetria_codigo         ON telemetria_escaner (codigo_escaneado, fecha_escaneo DESC);
