----- TIPOS DE DATOS PERSONALIZADOS (ENUM) -----
CREATE TYPE tipo_obra           AS ENUM ('diagnóstico', 'instalación', 'reparación');
CREATE TYPE estado_obra         AS ENUM ('pendiente', 'en proceso', 'finalizada');
CREATE TYPE estado_articulo     AS ENUM ('en bodega', 'en terreno', 'sin stock');
CREATE TYPE tipo_movimiento     AS ENUM ('ingreso', 'salida', 'merma', 'ajuste', 'modificacion', 'eliminacion');
CREATE TYPE accion_autorizacion AS ENUM ('modificar', 'eliminar');
CREATE TYPE estado_autorizacion AS ENUM ('pendiente', 'aprobada', 'rechazada');
CREATE TYPE estado_despacho     AS ENUM ('pendiente', 'despachado', 'entregado', 'anulado');
CREATE TYPE resultado_escaner   AS ENUM ('encontrado', 'no_encontrado', 'error_lectura');

----- TABLAS MAESTRAS E INDEPENDIENTES -----
----- Perfiles de usuario y sus permisos a nivel de negocio (RBAC) -----
CREATE TABLE rol (
    id_rol              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre              VARCHAR(25) NOT NULL,
    descripcion         VARCHAR(200),
    ----- TRUE: puede editar/eliminar artículos directamente sin solicitar permiso (Administrador) -----
    exento_autorizacion BOOLEAN NOT NULL DEFAULT FALSE,
    ----- TRUE: puede aprobar o rechazar solicitudes de otros usuarios (Administrador) -----
    puede_autorizar     BOOLEAN NOT NULL DEFAULT FALSE,
    activo              BOOLEAN NOT NULL DEFAULT TRUE
);

----- Clasificación de los artículos del inventario -----
CREATE TABLE categoria (
    id_categoria INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre       VARCHAR(200) NOT NULL,
    activo       BOOLEAN NOT NULL DEFAULT TRUE
);

----- Espacios físicos donde se almacena el inventario -----
CREATE TABLE ubicacion (
    id_ubicacion INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bodega       VARCHAR(100) NOT NULL,
    detalle      VARCHAR(100),
    activo       BOOLEAN NOT NULL DEFAULT TRUE
);

----- Clientes receptores de obras y despachos -----
CREATE TABLE cliente (
    id_cliente         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombres            VARCHAR(100) NOT NULL,
    apellidos          VARCHAR(100) NOT NULL,
    rut                VARCHAR(12)  NOT NULL,
    correo_electronico VARCHAR(100),
    telefono           VARCHAR(9),
    direccion          VARCHAR(200),
    activo             BOOLEAN NOT NULL DEFAULT TRUE
);

----- Proveedores que emiten facturas de compra -----
CREATE TABLE proveedor (
    id_proveedor       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    razon_social       VARCHAR(150) NOT NULL,
    rut                VARCHAR(12)  NOT NULL,
    correo_electronico VARCHAR(100),
    telefono           VARCHAR(9),
    direccion          VARCHAR(200),
    activo             BOOLEAN NOT NULL DEFAULT TRUE
);

----- USUARIOS E INVENTARIO PRINCIPAL -----
----- Cuentas de acceso al sistema vinculadas a un rol -----
CREATE TABLE usuario (
    id_usuario         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_rol             INT NOT NULL REFERENCES rol(id_rol),
    nombres            VARCHAR(100) NOT NULL,
    apellidos          VARCHAR(100) NOT NULL,
    rut                VARCHAR(12)  NOT NULL,
    correo_electronico VARCHAR(100) NOT NULL,
    telefono           VARCHAR(9),
    usuario            VARCHAR(100) NOT NULL,
    password_hash      VARCHAR(255) NOT NULL,
    activo             BOOLEAN      NOT NULL DEFAULT TRUE
);

----- Catálogo de productos/insumos en bodega -----
CREATE TABLE articulo (
    id_articulo      INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_categoria     INT NOT NULL REFERENCES categoria(id_categoria),
    id_ubicacion     INT NOT NULL REFERENCES ubicacion(id_ubicacion),
    codigo_de_barras VARCHAR(20),
    nombre           VARCHAR(200) NOT NULL,
    stock_actual     INT NOT NULL DEFAULT 0 CHECK (stock_actual >= 0),
    stock_critico    INT NOT NULL DEFAULT 0 CHECK (stock_critico >= 0),
    unidad_de_medida VARCHAR(25) NOT NULL,
    precio           NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (precio >= 0),
    fecha_ingreso    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    estado           estado_articulo NOT NULL DEFAULT 'en bodega',
    activo           BOOLEAN NOT NULL DEFAULT TRUE
);

----- GESTIÓN DE OBRAS Y OPERACIONES EN TERRENO -----
----- Proyectos asignados a un técnico y un cliente -----
CREATE TABLE obra (
    id_obra       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_usuario    INT NOT NULL REFERENCES usuario(id_usuario), -- Técnico responsable
    id_cliente    INT NOT NULL REFERENCES cliente(id_cliente),
    nombre        VARCHAR(150) NOT NULL,
    tipo          tipo_obra NOT NULL DEFAULT 'instalación',
    estado        estado_obra NOT NULL DEFAULT 'pendiente',
    fecha_inicio  DATE,
    fecha_termino DATE,
    observaciones VARCHAR(500),
    activo        BOOLEAN NOT NULL DEFAULT TRUE,
    ----- Garantiza que la fecha de término nunca sea anterior a la de inicio -----
    CHECK (fecha_termino IS NULL OR fecha_inicio IS NULL OR fecha_termino >= fecha_inicio)
);

----- Detalle de Obra -----
CREATE TABLE detalle_obra (
    id_detalle       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_obra          INT NOT NULL REFERENCES obra(id_obra),
    observaciones    VARCHAR(500)
);

----- Bitácora de avances u observaciones de obra -----
CREATE TABLE reporte (
    id_reporte    INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_obra       INT NOT NULL REFERENCES obra(id_obra),
    id_usuario    INT NOT NULL REFERENCES usuario(id_usuario),
    fecha         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    observaciones VARCHAR(500)
);

----- Requerimientos de materiales hechos por técnicos desde terreno -----
CREATE TABLE solicitud_articulo (
    id_solicitud    INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_usuario      INT NOT NULL REFERENCES usuario(id_usuario),
    id_obra         INT NOT NULL REFERENCES obra(id_obra),
    fecha           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    justificacion   VARCHAR(500)
);

----- Detalle Solicitud Articulo -----
CREATE TABLE detalle_solicitud (
    id_detalle   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_solicitud INT NOT NULL REFERENCES solicitud_articulo(id_solicitud),
    id_articulo  INT NOT NULL REFERENCES articulo(id_articulo),
    cantidad     INT NOT NULL CHECK (cantidad > 0),
    CONSTRAINT   uq_solicitud_articulo UNIQUE (id_solicitud, id_articulo)
);

----- MOVIMIENTOS DE INVENTARIO (MERMAS, COMPRAS Y DESPACHOS) -----
----- Registro de pérdidas, daños o extravíos de stock -----
CREATE TABLE merma (
    id_merma      INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_articulo   INT NOT NULL REFERENCES articulo(id_articulo),
    id_usuario    INT NOT NULL REFERENCES usuario(id_usuario),
    fecha         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    motivo        VARCHAR(100) NOT NULL,
    cantidad      INT NOT NULL CHECK (cantidad > 0),
    justificacion VARCHAR(500)
);

----- Cabecera de documentos de compra a proveedores -----
CREATE TABLE factura (
    id_factura   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_proveedor INT NOT NULL REFERENCES proveedor(id_proveedor),
    id_usuario   INT NOT NULL REFERENCES usuario(id_usuario),
    id_ubicacion INT NOT NULL REFERENCES ubicacion(id_ubicacion),
    numero       VARCHAR(30) NOT NULL,
    fecha_compra DATE NOT NULL,
    comprobante  VARCHAR(255),
    monto_neto   NUMERIC(12, 2) NOT NULL CHECK (monto_neto >= 0),
    iva          NUMERIC(12, 2) NOT NULL CHECK (iva >= 0),
    monto_bruto  NUMERIC(12, 2) NOT NULL CHECK (monto_bruto >= 0),
    ----- Evita registrar dos veces el mismo número de factura para un mismo proveedor -----
    CONSTRAINT uq_factura_proveedor UNIQUE (id_proveedor, numero),
    ----- Valida cuadratura matemática básica de la factura -----
    CONSTRAINT chk_factura_totales CHECK (monto_bruto = monto_neto + iva)
);

----- Ítems comprados dentro de cada factura (alimentan stock e ingresos en Cardex) -----
CREATE TABLE detalle_factura (
    id_detalle      INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_factura      INT NOT NULL REFERENCES factura(id_factura),
    id_articulo     INT NOT NULL REFERENCES articulo(id_articulo),
    cantidad        INT NOT NULL CHECK (cantidad > 0),
    precio_unitario NUMERIC(12, 2) NOT NULL CHECK (precio_unitario >= 0) -- Corregido typo (12,2)
);

----- Conformidad de recepción física de una compra en bodega -----
CREATE TABLE recepcion (
    id_recepcion    INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_factura      INT NOT NULL REFERENCES factura(id_factura),
    id_usuario      INT NOT NULL REFERENCES usuario(id_usuario),
    fecha_entrega   DATE,
    fecha_recepcion DATE,
    firma           VARCHAR(255),
    observaciones   VARCHAR(500),
    ----- La recepción no puede ser anterior a la fecha de entrega -----
    CHECK (fecha_entrega IS NULL OR fecha_recepcion IS NULL OR fecha_recepcion >= fecha_entrega)
);

----- Cabecera de salidas de bodega hacia clientes u obras
CREATE TABLE despacho (
    id_despacho       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_cliente        INT NOT NULL REFERENCES cliente(id_cliente),
    id_usuario        INT NOT NULL REFERENCES usuario(id_usuario),
    id_obra           INT REFERENCES obra(id_obra), -- Opcional (NULL si es venta directa sin obra)
    fecha_despacho    DATE,
    fecha_entrega     DATE,
    estado            estado_despacho NOT NULL DEFAULT 'pendiente',
    boleta            VARCHAR(255),
    direccion_entrega VARCHAR(200),
    ----- La entrega no puede ser anterior al despacho -----
    CHECK (fecha_despacho IS NULL OR fecha_entrega IS NULL OR fecha_entrega >= fecha_despacho)
);

----- Ítems incluidos en cada despacho (descuentan stock y generan salidas en Cardex) -----
CREATE TABLE detalle_despacho (
    id_detalle  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_despacho INT NOT NULL REFERENCES despacho(id_despacho),
    id_articulo INT NOT NULL REFERENCES articulo(id_articulo),
    cantidad    INT NOT NULL CHECK (cantidad > 0)
);

----- AUDITORÍA INALTERABLE (CARDEX) Y FLUJO DE AUTORIZACIONES -----
----- Historial cronológico e inmutable de todos los movimientos y cambios de artículos -----
----- En ingreso/salida/merma la cantidad es positiva; en ajuste es el efecto firmado sobre el stock (+ sube, - baja) -----
CREATE TABLE cardex (
    id_movimiento       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_articulo         INT NOT NULL REFERENCES articulo(id_articulo),
    id_usuario          INT NOT NULL REFERENCES usuario(id_usuario),
    id_detalle_factura  INT NULL REFERENCES detalle_factura(id_detalle),
    id_detalle_despacho INT NULL REFERENCES detalle_despacho(id_detalle),
    id_merma            INT NULL REFERENCES merma(id_merma),
    id_obra             INT NULL REFERENCES obra(id_obra),
    fecha               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tipo                tipo_movimiento NOT NULL,
    cantidad            INT NOT NULL,
    stock_resultante    INT NOT NULL CHECK (stock_resultante >= 0),
    costo_unitario      NUMERIC(12, 2),
    -- Garantiza que un movimiento provenga de a lo más un documento origen
    CHECK (num_nonnulls(id_detalle_factura, id_detalle_despacho, id_merma) <= 1)
);

----- Solicitudes de permiso para editar o eliminar registros de cualquier tabla (excepto Cardex) -----
CREATE TABLE autorizacion (
    id_autorizacion  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_movimiento    INT NULL REFERENCES cardex(id_movimiento),
    id_solicitante   INT NOT NULL REFERENCES usuario(id_usuario),
    id_autorizador   INT NULL REFERENCES usuario(id_usuario),
    ----- Tabla y clave primaria del registro a intervenir (claves compuestas se unen con '-') -----
    tabla_afectada   VARCHAR(50) NOT NULL CHECK (tabla_afectada IN (
                         'rol', 'categoria', 'ubicacion', 'cliente', 'proveedor', 'usuario', 'articulo', 'obra', 'detalle_obra', 'reporte',
                         'solicitud_articulo','detalle_solicitud', 'merma', 'factura', 'detalle_factura', 'recepcion', 'despacho', 'detalle_despacho')),

    accion           accion_autorizacion NOT NULL,
    motivo           VARCHAR(150) NOT NULL,
    justificacion    VARCHAR(500) NOT NULL,
    datos_propuestos JSONB NULL,          -- Objeto JSON con los campos exactos a modificar
    estado           estado_autorizacion NOT NULL DEFAULT 'pendiente',
    ejecutada        BOOLEAN NOT NULL DEFAULT FALSE,  -- Evita reutilizar una misma aprobación
    fecha_solicitud  DATE NOT NULL DEFAULT CURRENT_DATE,
    fecha_resolucion DATE NULL,
    ----- Impide que un usuario apruebe su propia solicitud -----
    CHECK (id_autorizador IS NULL OR id_autorizador <> id_solicitante),
    ----- Si deja de estar pendiente, debe registrar quién la resolvió -----
    CHECK (estado = 'pendiente' OR id_autorizador IS NOT NULL),
    ----- Solo puede marcarse como ejecutada si fue aprobada previamente -----
    CHECK (NOT ejecutada OR estado = 'aprobada'),
    ----- Toda solicitud de modificación debe detallar los datos propuestos -----
    CHECK (accion <> 'modificar' OR datos_propuestos IS NOT NULL)
);

ALTER TABLE autorizacion
    ALTER COLUMN id_movimiento DROP NOT NULL,
    ALTER COLUMN id_autorizador DROP NOT NULL,
    ALTER COLUMN ejecutada SET DEFAULT FALSE,
    ALTER COLUMN fecha_solicitud SET DEFAULT CURRENT_DATE;

----- ESCÁNER DE CÓDIGO DE BARRAS -----
CREATE TABLE telemetria_escaner (
    id_telemetria       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_usuario          INT NOT NULL REFERENCES usuario(id_usuario),
    id_articulo         INT NULL REFERENCES articulo(id_articulo), -- NULL si el código no existe
    codigo_escaneado    VARCHAR(50) NOT NULL,
    resultado           resultado_escaner NOT NULL,
    tiempo_respuesta_ms INT NOT NULL CHECK (tiempo_respuesta_ms >= 0),
    fecha_escaneo       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (resultado <> 'encontrado' OR id_articulo IS NOT NULL)
);