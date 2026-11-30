import React, { useState, useEffect, useRef } from 'react';
import { apiFetch } from '../../services/api';

export default function Cardex() {
    const comprobanteRef = useRef(null);

    const [movimientos, setMovimientos] = useState([]);
    const [cargando, setCargando] = useState(true);
    const [errorCarga, setErrorCarga] = useState('');
    const [busqueda, setBusqueda] = useState('');
    const [filtroTipo, setFiltroTipo] = useState('');
    const [fechaDesde, setFechaDesde] = useState('');
    const [fechaHasta, setFechaHasta] = useState('');
    const [movimientoSeleccionado, setMovimientoSeleccionado] = useState(null);
    const [modoImpresion, setModoImpresion] = useState('ficha'); // 'ficha' | 'historial'

    // Selección y alcance de exportación/impresión
    const [seleccionados, setSeleccionados] = useState([]);
    const [alcanceExportacion, setAlcanceExportacion] = useState('filtrados'); // 'filtrados' | 'pagina' | 'seleccionados'

    // Paginación y cantidad visible
    const [filasPorPagina, setFilasPorPagina] = useState(10);
    const [paginaActual, setPaginaActual] = useState(1);

    const normalizarTexto = (txt) =>
        String(txt || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .toLowerCase()
            .trim();

    const formatearDetalleDoc = (valor) => {
        if (valor === null || valor === undefined || valor === '') return '—';
        if (typeof valor === 'object') {
            return valor.numero || valor.folio || valor.codigo || valor.id || JSON.stringify(valor);
        }
        return String(valor);
    };

    useEffect(() => {
        setCargando(true);
        setErrorCarga('');
        apiFetch('/cardex/')
            .then((data) => {
                const lista = Array.isArray(data) ? data : (data.movimientos || []);
                if (lista.length > 0) {
                    const normalizados = lista.map((mov, idx) => ({
                        id_cardex: mov.id_cardex ?? mov.id ?? idx + 1,
                        fecha: mov.fecha ?? mov.created_at ?? 'Sin fecha',
                        id_articulo: mov.id_articulo ?? mov.sku ?? '-',
                        articulo_nombre: mov.articulo_nombre ?? mov.nombre ?? mov.sku ?? 'Artículo',
                        id_usuario: mov.id_usuario ?? null,
                        usuario_nombre: mov.usuario_nombre ?? mov.usuario ?? 'Usuario FYAG',
                        tipo_movimiento: mov.tipo_movimiento ?? mov.tipo ?? 'Ingreso',
                        referencia: mov.referencia ?? 'Registro sistema',
                        detalle_despacho: mov.detalle_despacho ?? mov.id_detalle_despacho ?? null,
                        detalle_factura: mov.detalle_factura ?? mov.id_detalle_factura ?? null,
                        cantidad: Number(mov.cantidad ?? 0),
                        stock_resultante: Number(mov.stock_resultante ?? mov.stock ?? 0),
                        costo_unitario: Number(mov.costo_unitario ?? mov.precio_neto ?? 0),
                        observacion: mov.observacion ?? ''
                    }));
                    setMovimientos(normalizados);
                    setMovimientoSeleccionado(normalizados[0]);
                } else {
                    setMovimientos([]);
                    setMovimientoSeleccionado(null);
                }
            })
            .catch((err) => {
                console.error('Error al cargar Cardex desde el servidor:', err.message);
                setMovimientos([]);
                setMovimientoSeleccionado(null);
                setErrorCarga(err?.message || 'No se pudieron cargar los movimientos del Cardex desde el servidor.');
            })
            .finally(() => {
                setCargando(false);
            });
    }, []);

    // Reinicia a la página 1 cuando cambian los filtros o el tamaño de página
    useEffect(() => {
        setPaginaActual(1);
    }, [busqueda, filtroTipo, fechaDesde, fechaHasta, filasPorPagina]);

    const formatearCLP = (valor) => {
        return new Intl.NumberFormat('es-CL', {
            style: 'currency',
            currency: 'CLP',
            maximumFractionDigits: 0
        }).format(valor);
    };

    const formatearFechaHora = (valor) => {
        if (!valor || valor === 'Sin fecha') return 'Sin fecha';
        const fechaObj = new Date(valor);
        if (Number.isNaN(fechaObj.getTime())) {
            return String(valor).replace('T', ' ').slice(0, 16);
        }
        return fechaObj.toLocaleString('es-CL', {
            day: '2-digit',
            month: '2-digit',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
    };

    const esEgresoStock = (tipo, cantidad) => {
        const t = normalizarTexto(tipo);
        if (t.includes('salida') || t.includes('egreso') || t.includes('merma') || t.includes('eliminacion')) return true;
        return Number(cantidad) < 0;
    };

    const obtenerCantidadConSigno = (tipo, cantidad) => {
        const absCant = Math.abs(Number(cantidad ?? 0));
        return esEgresoStock(tipo, cantidad) ? -absCant : absCant;
    };

    const obtenerEstiloTipo = (tipo) => {
        const tipoNormalizado = normalizarTexto(tipo);
        if (tipoNormalizado.includes('ingreso')) {
            return {
                claseBadge: 'bg-success text-white',
                colorBorde: '#198754',
                icono: 'bi-arrow-down-circle-fill'
            };
        }
        if (tipoNormalizado.includes('salida') || tipoNormalizado.includes('egreso')) {
            return {
                claseBadge: 'bg-danger text-white',
                colorBorde: '#dc3545',
                icono: 'bi-arrow-up-circle-fill'
            };
        }
        if (tipoNormalizado.includes('merma')) {
            return {
                claseBadge: 'bg-danger text-white',
                colorBorde: '#dc3545',
                icono: 'bi-exclamation-octagon-fill'
            };
        }
        if (tipoNormalizado.includes('ajuste')) {
            return {
                claseBadge: 'bg-warning text-dark',
                colorBorde: '#d97706',
                icono: 'bi-sliders'
            };
        }
        if (tipoNormalizado.includes('modificacion')) {
            return {
                claseBadge: 'bg-info text-dark',
                colorBorde: '#0dcaf0',
                icono: 'bi-pencil-square'
            };
        }
        if (tipoNormalizado.includes('eliminacion')) {
            return {
                claseBadge: 'bg-dark text-white',
                colorBorde: '#212529',
                icono: 'bi-trash-fill'
            };
        }
        return {
            claseBadge: 'bg-secondary text-white',
            colorBorde: '#6c757d',
            icono: 'bi-record-circle'
        };
    };

    const movimientosFiltrados = movimientos.filter((mov) => {
        const coincideTipo =
            filtroTipo === '' ||
            normalizarTexto(mov.tipo_movimiento) === normalizarTexto(filtroTipo);

        const termino = normalizarTexto(busqueda);
        const coincideBusqueda =
            !termino ||
            String(mov.id_cardex).includes(termino) ||
            normalizarTexto(mov.articulo_nombre).includes(termino) ||
            normalizarTexto(mov.usuario_nombre).includes(termino) ||
            normalizarTexto(mov.referencia).includes(termino) ||
            normalizarTexto(formatearDetalleDoc(mov.detalle_despacho)).includes(termino) ||
            normalizarTexto(formatearDetalleDoc(mov.detalle_factura)).includes(termino);

        let coincideFecha = true;
        if (fechaDesde || fechaHasta) {
            const fechaMov = new Date(mov.fecha);
            if (Number.isNaN(fechaMov.getTime())) {
                coincideFecha = false;
            } else {
                if (fechaDesde && fechaMov < new Date(`${fechaDesde}T00:00:00`)) {
                    coincideFecha = false;
                }
                if (fechaHasta && fechaMov > new Date(`${fechaHasta}T23:59:59`)) {
                    coincideFecha = false;
                }
            }
        }

        return coincideTipo && coincideBusqueda && coincideFecha;
    });

    const totalPaginas = Math.max(1, Math.ceil(movimientosFiltrados.length / filasPorPagina));
    const paginaSegura = Math.min(paginaActual, totalPaginas);
    const indiceInicio = (paginaSegura - 1) * filasPorPagina;
    const indiceFin = Math.min(indiceInicio + filasPorPagina, movimientosFiltrados.length);
    const movimientosPaginados = movimientosFiltrados.slice(indiceInicio, indiceFin);

    // Movimientos que realmente se imprimirán o exportarán según el alcance elegido
    const movimientosSeleccionadosFiltrados = movimientosFiltrados.filter((mov) =>
        seleccionados.includes(mov.id_cardex)
    );

    const movimientosAExportar =
        alcanceExportacion === 'pagina'
            ? movimientosPaginados
            : alcanceExportacion === 'seleccionados'
            ? movimientosSeleccionadosFiltrados
            : movimientosFiltrados;

    const todosEnPaginaSeleccionados =
        movimientosPaginados.length > 0 &&
        movimientosPaginados.every((mov) => seleccionados.includes(mov.id_cardex));

    const toggleSeleccionMovimiento = (idCardex) => {
        setSeleccionados((prev) =>
            prev.includes(idCardex) ? prev.filter((id) => id !== idCardex) : [...prev, idCardex]
        );
    };

    const toggleSeleccionarPagina = () => {
        const idsPagina = movimientosPaginados.map((mov) => mov.id_cardex);
        if (todosEnPaginaSeleccionados) {
            setSeleccionados((prev) => prev.filter((id) => !idsPagina.includes(id)));
        } else {
            setSeleccionados((prev) => Array.from(new Set([...prev, ...idsPagina])));
        }
    };

    const handleSeleccionarYVerComprobante = (mov) => {
        setMovimientoSeleccionado(mov);
        setTimeout(() => {
            comprobanteRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 50);
    };

    const handleImprimir = (modo) => {
        if (modo === 'historial' && movimientosAExportar.length === 0) return;
        setModoImpresion(modo);
        setTimeout(() => {
            window.print();
        }, 150);
    };

    const handleExportarExcel = () => {
        if (movimientosAExportar.length === 0) return;

        const escaparCSV = (valor) => {
            const texto = String(valor ?? '').replace(/"/g, '""');
            return `"${texto}"`;
        };

        const encabezados = [
            'ID Mov.',
            'Fecha/Hora',
            'Artículo',
            'Usuario',
            'Tipo',
            'Referencia',
            'Det. Despacho',
            'Det. Factura',
            'Cantidad',
            'Stock Resultante',
            'Costo Unitario (CLP)',
            'Observación'
        ];

        const filas = movimientosAExportar.map((mov) => {
            const cantSignada = obtenerCantidadConSigno(mov.tipo_movimiento, mov.cantidad);
            return [
                `#${mov.id_cardex}`,
                formatearFechaHora(mov.fecha),
                mov.articulo_nombre,
                mov.usuario_nombre,
                mov.tipo_movimiento,
                mov.referencia,
                formatearDetalleDoc(mov.detalle_despacho),
                formatearDetalleDoc(mov.detalle_factura),
                cantSignada,
                mov.stock_resultante,
                mov.costo_unitario,
                mov.observacion || ''
            ]
                .map(escaparCSV)
                .join(';');
        });

        const contenidoCSV = '\uFEFF' + [encabezados.map(escaparCSV).join(';'), ...filas].join('\r\n');
        const blob = new Blob([contenidoCSV], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const enlace = document.createElement('a');
        const fechaArchivo = new Date().toISOString().slice(0, 10);
        enlace.href = url;
        enlace.setAttribute('download', `Cardex_FYAG_${fechaArchivo}.csv`);
        document.body.appendChild(enlace);
        enlace.click();
        document.body.removeChild(enlace);
        URL.revokeObjectURL(url);
    };

    const cantidadSignadaSeleccionada = movimientoSeleccionado
        ? obtenerCantidadConSigno(movimientoSeleccionado.tipo_movimiento, movimientoSeleccionado.cantidad)
        : 0;
    const estiloSeleccionado = movimientoSeleccionado
        ? obtenerEstiloTipo(movimientoSeleccionado.tipo_movimiento)
        : null;

    return (
        <div className="container-xl mt-4 mt-md-5 mb-5">
            {/* Tarjeta Principal: Historial de Movimientos */}
            <div
                className={`shadow-lg mb-5 ${modoImpresion === 'ficha' ? 'd-print-none' : 'fyag-print-section'}`}
                style={{ borderRadius: '25px', overflow: 'hidden' }}
            >
                <div
                    className="d-flex flex-column flex-md-row justify-content-between align-items-md-center p-4 px-md-5 gap-3"
                    style={{ backgroundColor: '#2b3d52', color: 'white' }}
                >
                    <div className="d-flex align-items-center">
                        <img
                            src="/img/logo-fyag.png"
                            alt="Logo FYAG"
                            style={{ height: '60px', objectFit: 'contain', flexShrink: 0 }}
                        />
                        <div className="ms-3 ms-md-4">
                            <h3 className="mb-0 fw-semibold">Cardex FYAG</h3>
                            <span className="small opacity-75">Registro e historial auditable de movimientos del inventario</span>
                        </div>
                    </div>
                    <div className="d-flex flex-wrap align-items-center gap-2 d-print-none">
                        <select
                            aria-label="Alcance de exportación o impresión"
                            value={alcanceExportacion}
                            onChange={(e) => setAlcanceExportacion(e.target.value)}
                            className="form-select form-select-sm bg-white text-dark fw-semibold rounded-pill px-3"
                            style={{ width: 'auto', minHeight: '44px', border: 'none' }}
                        >
                            <option value="filtrados">Todos los filtrados ({movimientosFiltrados.length})</option>
                            <option value="pagina">Solo página actual ({movimientosPaginados.length})</option>
                            <option value="seleccionados">Solo seleccionados ({movimientosSeleccionadosFiltrados.length})</option>
                        </select>
                        <button
                            type="button"
                            onClick={handleExportarExcel}
                            disabled={cargando || movimientosAExportar.length === 0}
                            className="btn btn-light rounded-pill px-4 fw-semibold"
                            style={{ color: '#198754', minHeight: '44px' }}
                        >
                            <i className="bi bi-file-earmark-excel me-2"></i> Exportar Excel
                        </button>
                        <button
                            type="button"
                            onClick={() => handleImprimir('historial')}
                            disabled={cargando || movimientosAExportar.length === 0}
                            className="btn btn-light rounded-pill px-4 fw-semibold"
                            style={{ color: '#2b3d52', minHeight: '44px' }}
                        >
                            <i className="bi bi-file-earmark-pdf me-2"></i> Imprimir / PDF
                        </button>
                    </div>
                </div>

                <div className="bg-white p-3 p-md-5 border-top-0">
                    {errorCarga && (
                        <div className="alert alert-danger mb-4 d-print-none" role="alert">
                            {errorCarga}
                        </div>
                    )}

                    {/* Filtros con altura táctil >= 48px (ocultos al imprimir) */}
                    <div className="row g-3 mb-4 d-print-none">
                        <div className="col-12 col-md-5">
                            <input
                                type="text"
                                value={busqueda}
                                onChange={(e) => setBusqueda(e.target.value)}
                                className="form-control bg-light border-light shadow-sm"
                                style={{ minHeight: '48px' }}
                                placeholder="Buscar por ID, artículo, usuario, referencia, despacho o factura..."
                            />
                        </div>
                        <div className="col-12 col-md-3">
                            <select
                                value={filtroTipo}
                                onChange={(e) => setFiltroTipo(e.target.value)}
                                className="form-select bg-light border-light shadow-sm text-dark"
                                style={{ minHeight: '48px' }}
                            >
                                <option value="">Todos los tipos</option>
                                <option value="Ingreso">Ingreso</option>
                                <option value="Salida">Salida</option>
                                <option value="Merma">Merma</option>
                                <option value="Ajuste">Ajuste</option>
                                <option value="Modificación">Modificación</option>
                                <option value="Eliminación">Eliminación</option>
                            </select>
                        </div>
                        <div className="col-6 col-md-2">
                            <input
                                type="date"
                                value={fechaDesde}
                                onChange={(e) => setFechaDesde(e.target.value)}
                                className="form-control bg-light border-light shadow-sm"
                                style={{ minHeight: '48px' }}
                                title="Fecha desde"
                            />
                        </div>
                        <div className="col-6 col-md-2">
                            <input
                                type="date"
                                value={fechaHasta}
                                onChange={(e) => setFechaHasta(e.target.value)}
                                className="form-control bg-light border-light shadow-sm"
                                style={{ minHeight: '48px' }}
                                title="Fecha hasta"
                            />
                        </div>
                    </div>

                    {/* Barra superior de control: selección + selector de cantidad por página */}
                    <div className="d-flex flex-column flex-sm-row justify-content-between align-items-sm-center gap-2 mb-3 d-print-none">
                        <div className="d-flex flex-wrap align-items-center gap-2">
                            <p className="small text-muted mb-0">
                                <i className="bi bi-hand-index-thumb me-1"></i>
                                Seleccione una fila para ver su comprobante o marque casillas para exportar solo esos registros.
                            </p>
                            {seleccionados.length > 0 && (
                                <button
                                    type="button"
                                    onClick={() => setSeleccionados([])}
                                    className="btn btn-sm btn-outline-secondary rounded-pill px-3"
                                >
                                    Limpiar selección ({seleccionados.length})
                                </button>
                            )}
                        </div>
                        <div className="d-flex align-items-center gap-2">
                            <label htmlFor="selectFilasCardex" className="small text-muted fw-semibold mb-0">
                                Mostrar:
                            </label>
                            <select
                                id="selectFilasCardex"
                                value={filasPorPagina}
                                onChange={(e) => setFilasPorPagina(Number(e.target.value))}
                                className="form-select form-select-sm bg-light border-secondary-subtle fw-semibold"
                                style={{ width: 'auto', minHeight: '36px' }}
                            >
                                <option value={10}>10</option>
                                <option value={15}>15</option>
                                <option value={25}>25</option>
                                <option value={50}>50</option>
                            </select>
                            <span className="small text-muted">por página</span>
                        </div>
                    </div>

                    {/* VISTA ESCRITORIO (SOLO PANTALLA): Tabla paginada */}
                    <div className="d-none d-md-block d-print-none table-responsive shadow-sm rounded border">
                        <table className="table table-hover align-middle mb-0">
                            <thead style={{ backgroundColor: '#f4f6f8', color: '#2b3d52' }}>
                                <tr>
                                    <th className="py-3 ps-3 text-center" style={{ width: '42px' }}>
                                        <input
                                            type="checkbox"
                                            className="form-check-input"
                                            checked={todosEnPaginaSeleccionados}
                                            onChange={toggleSeleccionarPagina}
                                            title="Seleccionar todos en esta página"
                                        />
                                    </th>
                                    <th className="py-3">ID Mov.</th>
                                    <th className="py-3">Fecha/Hora</th>
                                    <th className="py-3">Artículo</th>
                                    <th className="py-3">Usuario</th>
                                    <th className="py-3 text-center">Tipo</th>
                                    <th className="py-3">Referencia</th>
                                    <th className="py-3">Det. Despacho</th>
                                    <th className="py-3">Det. Factura</th>
                                    <th className="py-3 text-center">Cant.</th>
                                    <th className="py-3 text-center">Stock Result.</th>
                                    <th className="py-3 text-end px-4">Costo Unit.</th>
                                </tr>
                            </thead>
                            <tbody>
                                {cargando ? (
                                    <tr>
                                        <td colSpan="12" className="text-center py-4 text-muted">
                                            Cargando movimientos del Cardex...
                                        </td>
                                    </tr>
                                ) : movimientosPaginados.length === 0 ? (
                                    <tr>
                                        <td colSpan="12" className="text-center py-4 text-muted">
                                            {errorCarga
                                                ? 'No hay datos disponibles por un error de conexión o autenticación.'
                                                : 'No se encontraron movimientos con los filtros aplicados.'}
                                        </td>
                                    </tr>
                                ) : (
                                    movimientosPaginados.map((mov) => {
                                        const estaSeleccionado =
                                            movimientoSeleccionado &&
                                            movimientoSeleccionado.id_cardex === mov.id_cardex;
                                        const marcado = seleccionados.includes(mov.id_cardex);
                                        const estilo = obtenerEstiloTipo(mov.tipo_movimiento);
                                        const cantSignada = obtenerCantidadConSigno(mov.tipo_movimiento, mov.cantidad);

                                        return (
                                            <tr
                                                key={mov.id_cardex}
                                                onClick={() => setMovimientoSeleccionado(mov)}
                                                className={estaSeleccionado ? 'table-active' : ''}
                                                style={{ cursor: 'pointer' }}
                                            >
                                                <td
                                                    className="ps-3 text-center"
                                                    onClick={(e) => e.stopPropagation()}
                                                >
                                                    <input
                                                        type="checkbox"
                                                        className="form-check-input"
                                                        checked={marcado}
                                                        onChange={() => toggleSeleccionMovimiento(mov.id_cardex)}
                                                        aria-label={`Seleccionar movimiento #${mov.id_cardex}`}
                                                    />
                                                </td>
                                                <td className="fw-semibold text-muted">#{mov.id_cardex}</td>
                                                <td className="small text-muted">{formatearFechaHora(mov.fecha)}</td>
                                                <td className="fw-semibold">{mov.articulo_nombre}</td>
                                                <td className="small">{mov.usuario_nombre}</td>
                                                <td className="text-center">
                                                    <span className={`badge ${estilo.claseBadge} px-3 py-2 rounded-pill`}>
                                                        <i className={`bi ${estilo.icono} me-1`}></i>
                                                        {mov.tipo_movimiento}
                                                    </span>
                                                </td>
                                                <td className="small text-muted">{mov.referencia}</td>
                                                <td className="small text-muted">{formatearDetalleDoc(mov.detalle_despacho)}</td>
                                                <td className="small text-muted">{formatearDetalleDoc(mov.detalle_factura)}</td>
                                                <td
                                                    className={`text-center fw-bold ${
                                                        cantSignada >= 0 ? 'text-success' : 'text-danger'
                                                    }`}
                                                >
                                                    {cantSignada > 0 ? `+${cantSignada}` : cantSignada}
                                                </td>
                                                <td className="text-center fw-semibold">{mov.stock_resultante}</td>
                                                <td className="text-end px-4 fw-semibold">
                                                    {formatearCLP(mov.costo_unitario)}
                                                </td>
                                            </tr>
                                        );
                                    })
                                )}
                            </tbody>
                        </table>
                    </div>

                    {/* VISTA EXCLUSIVA DE IMPRESIÓN / PDF: SEGÚN EL ALCANCE ELEGIDO */}
                    <div className="d-none d-print-block fyag-print-table-wrapper">
                        <div className="mb-2 small text-muted">
                            Movimientos impresos: <strong>{movimientosAExportar.length}</strong>
                            {alcanceExportacion === 'pagina'
                                ? ` · Página ${paginaSegura}`
                                : alcanceExportacion === 'seleccionados'
                                ? ' · Selección manual'
                                : ' · Todos los filtrados'}
                            {filtroTipo ? ` · Tipo: ${filtroTipo}` : ''}
                            {fechaDesde ? ` · Desde: ${fechaDesde}` : ''}
                            {fechaHasta ? ` · Hasta: ${fechaHasta}` : ''}
                            {busqueda ? ` · Búsqueda: "${busqueda}"` : ''}
                        </div>
                        <table className="table table-bordered table-sm align-middle mb-0 fyag-print-table">
                            <thead>
                                <tr>
                                    <th>ID</th>
                                    <th>Fecha/Hora</th>
                                    <th>Artículo</th>
                                    <th>Usuario</th>
                                    <th>Tipo</th>
                                    <th>Referencia</th>
                                    <th>Despacho</th>
                                    <th>Factura</th>
                                    <th className="text-center">Cant.</th>
                                    <th className="text-center">Stock</th>
                                    <th className="text-end">Costo Unit.</th>
                                </tr>
                            </thead>
                            <tbody>
                                {movimientosAExportar.map((mov) => {
                                    const cantSignada = obtenerCantidadConSigno(mov.tipo_movimiento, mov.cantidad);
                                    return (
                                        <tr key={`print-${mov.id_cardex}`}>
                                            <td>#{mov.id_cardex}</td>
                                            <td>{formatearFechaHora(mov.fecha)}</td>
                                            <td>{mov.articulo_nombre}</td>
                                            <td>{mov.usuario_nombre}</td>
                                            <td>{mov.tipo_movimiento}</td>
                                            <td>{mov.referencia}</td>
                                            <td>{formatearDetalleDoc(mov.detalle_despacho)}</td>
                                            <td>{formatearDetalleDoc(mov.detalle_factura)}</td>
                                            <td className="text-center fw-bold">
                                                {cantSignada > 0 ? `+${cantSignada}` : cantSignada}
                                            </td>
                                            <td className="text-center">{mov.stock_resultante}</td>
                                            <td className="text-end">{formatearCLP(mov.costo_unitario)}</td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>

                    {/* VISTA MÓVIL: Tarjetas (Cards) legibles con botones >= 48px */}
                    <div className="d-block d-md-none d-print-none">
                        {cargando ? (
                            <div className="text-center py-4 text-muted border rounded-4 bg-light">
                                Cargando movimientos del Cardex...
                            </div>
                        ) : movimientosPaginados.length === 0 ? (
                            <div className="text-center py-4 text-muted border rounded-4 bg-light">
                                {errorCarga
                                    ? 'No hay datos disponibles por un error de conexión o autenticación.'
                                    : 'No se encontraron movimientos con los filtros aplicados.'}
                            </div>
                        ) : (
                            <div className="d-flex flex-column gap-3">
                                {movimientosPaginados.map((mov) => {
                                    const estaSeleccionado =
                                        movimientoSeleccionado &&
                                        movimientoSeleccionado.id_cardex === mov.id_cardex;
                                    const marcado = seleccionados.includes(mov.id_cardex);
                                    const estilo = obtenerEstiloTipo(mov.tipo_movimiento);
                                    const cantSignada = obtenerCantidadConSigno(mov.tipo_movimiento, mov.cantidad);

                                    return (
                                        <div
                                            key={mov.id_cardex}
                                            className="card shadow-sm"
                                            style={{
                                                borderRadius: '16px',
                                                border: estaSeleccionado ? '2px solid #2b3d52' : '1px solid #e2e8f0',
                                                borderLeft: `6px solid ${estilo.colorBorde}`,
                                                backgroundColor: estaSeleccionado ? '#f1f5f9' : '#f8fafc'
                                            }}
                                        >
                                            <div className="card-body p-3">
                                                <div className="d-flex justify-content-between align-items-start gap-2 mb-2">
                                                    <div className="d-flex align-items-start gap-2">
                                                        <input
                                                            type="checkbox"
                                                            className="form-check-input mt-1"
                                                            checked={marcado}
                                                            onChange={() => toggleSeleccionMovimiento(mov.id_cardex)}
                                                            aria-label={`Seleccionar movimiento #${mov.id_cardex}`}
                                                        />
                                                        <div>
                                                            <span className="text-muted small fw-semibold d-block">
                                                                #{mov.id_cardex} · {formatearFechaHora(mov.fecha)}
                                                            </span>
                                                            <h6 className="fw-bold mb-0 mt-1" style={{ color: '#2b3d52' }}>
                                                                {mov.articulo_nombre}
                                                            </h6>
                                                        </div>
                                                    </div>
                                                    <span className={`badge ${estilo.claseBadge} px-2 py-2 rounded-pill flex-shrink-0`}>
                                                        <i className={`bi ${estilo.icono} me-1`}></i>
                                                        {mov.tipo_movimiento}
                                                    </span>
                                                </div>

                                                <div className="small text-muted mb-3">
                                                    <div><i className="bi bi-person me-2"></i>{mov.usuario_nombre}</div>
                                                    <div><i className="bi bi-file-text me-2"></i>{mov.referencia}</div>
                                                    {mov.detalle_despacho && (
                                                        <div><i className="bi bi-truck me-2"></i>Despacho: {formatearDetalleDoc(mov.detalle_despacho)}</div>
                                                    )}
                                                    {mov.detalle_factura && (
                                                        <div><i className="bi bi-receipt me-2"></i>Factura: {formatearDetalleDoc(mov.detalle_factura)}</div>
                                                    )}
                                                </div>

                                                <div className="row g-2 bg-white rounded-3 p-2 border mb-3 text-center">
                                                    <div className="col-4 border-end">
                                                        <span className="d-block text-muted" style={{ fontSize: '0.75rem' }}>Cantidad</span>
                                                        <span className={`fw-bold ${cantSignada >= 0 ? 'text-success' : 'text-danger'}`}>
                                                            {cantSignada > 0 ? `+${cantSignada}` : cantSignada}
                                                        </span>
                                                    </div>
                                                    <div className="col-4 border-end">
                                                        <span className="d-block text-muted" style={{ fontSize: '0.75rem' }}>Stock Final</span>
                                                        <span className="fw-bold text-dark">{mov.stock_resultante}</span>
                                                    </div>
                                                    <div className="col-4">
                                                        <span className="d-block text-muted" style={{ fontSize: '0.75rem' }}>Costo Unit.</span>
                                                        <span className="fw-bold text-dark">{formatearCLP(mov.costo_unitario)}</span>
                                                    </div>
                                                </div>

                                                <button
                                                    type="button"
                                                    onClick={() => handleSeleccionarYVerComprobante(mov)}
                                                    className={`btn w-100 fw-semibold ${
                                                        estaSeleccionado ? 'text-white' : 'btn-outline-secondary'
                                                    }`}
                                                    style={{
                                                        minHeight: '48px',
                                                        borderRadius: '12px',
                                                        backgroundColor: estaSeleccionado ? '#2b3d52' : 'white'
                                                    }}
                                                >
                                                    <i className="bi bi-file-earmark-text me-2"></i>
                                                    {estaSeleccionado ? 'Comprobante Seleccionado' : 'Ver Comprobante'}
                                                </button>
                                            </div>
                                        </div>
                                    );
                                })}
                            </div>
                        )}
                    </div>

                    {/* Controles de paginación */}
                    {!cargando && movimientosFiltrados.length > 0 && (
                        <div className="d-flex flex-column flex-sm-row justify-content-between align-items-center gap-3 mt-4 pt-3 border-top d-print-none">
                            <span className="small text-muted">
                                Mostrando <strong>{indiceInicio + 1}–{indiceFin}</strong> de{' '}
                                <strong>{movimientosFiltrados.length}</strong> movimientos
                            </span>
                            <div className="d-flex align-items-center gap-2">
                                <button
                                    type="button"
                                    disabled={paginaSegura <= 1}
                                    onClick={() => setPaginaActual((p) => Math.max(1, p - 1))}
                                    className="btn btn-sm btn-outline-secondary rounded-pill px-3"
                                >
                                    <i className="bi bi-chevron-left me-1"></i> Anterior
                                </button>
                                <span className="small fw-semibold px-2" style={{ color: '#2b3d52' }}>
                                    Página {paginaSegura} de {totalPaginas}
                                </span>
                                <button
                                    type="button"
                                    disabled={paginaSegura >= totalPaginas}
                                    onClick={() => setPaginaActual((p) => Math.min(totalPaginas, p + 1))}
                                    className="btn btn-sm btn-outline-secondary rounded-pill px-3"
                                >
                                    Siguiente <i className="bi bi-chevron-right ms-1"></i>
                                </button>
                            </div>
                        </div>
                    )}
                </div>
            </div>

            {/* Interfaz Print / Comprobante del Movimiento Seleccionado */}
            {movimientoSeleccionado && (
                <div
                    ref={comprobanteRef}
                    className={`shadow-lg bg-white border ${modoImpresion === 'historial' ? 'd-print-none' : 'fyag-print-section'}`}
                    style={{ borderRadius: '25px', overflow: 'hidden', maxWidth: '900px', margin: '0 auto' }}
                >
                    {/* Cabecera limpia del Comprobante */}
                    <div
                        className="d-flex justify-content-between align-items-center p-4 px-md-5 gap-3"
                        style={{ backgroundColor: '#2b3d52', color: 'white' }}
                    >
                        <div className="d-flex align-items-center">
                            <img
                                src="/img/logo-fyag.png"
                                alt="Logo FYAG"
                                style={{ height: '55px', objectFit: 'contain', flexShrink: 0 }}
                            />
                            <div className="ms-3 ms-md-4">
                                <h4 className="mb-0 fw-semibold">
                                    Comprobante de Cardex #{movimientoSeleccionado.id_cardex}
                                </h4>
                                <span className="small opacity-75">
                                    Documento de respaldo de movimiento de inventario — FYAG
                                </span>
                            </div>
                        </div>
                        {estiloSeleccionado && (
                            <span className={`badge ${estiloSeleccionado.claseBadge} px-3 py-2 rounded-pill flex-shrink-0`}>
                                <i className={`bi ${estiloSeleccionado.icono} me-1`}></i>
                                {movimientoSeleccionado.tipo_movimiento}
                            </span>
                        )}
                    </div>

                    {/* Cuerpo del Comprobante */}
                    <div className="p-4 p-md-5">
                        <div className="row g-4">
                            <div className="col-12 col-md-6 pe-md-4">
                                <h6 className="fw-bold text-uppercase small text-muted mb-3">
                                    Información del Movimiento
                                </h6>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">N° Movimiento:</span> #{movimientoSeleccionado.id_cardex}
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Fecha y Hora:</span> {formatearFechaHora(movimientoSeleccionado.fecha)}
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Tipo:</span>{' '}
                                    <span className={`badge ${estiloSeleccionado?.claseBadge || 'bg-secondary text-white'} px-3 py-1 rounded-pill`}>
                                        {movimientoSeleccionado.tipo_movimiento}
                                    </span>
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Documento / Referencia:</span> {movimientoSeleccionado.referencia}
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Detalle Despacho:</span> {formatearDetalleDoc(movimientoSeleccionado.detalle_despacho)}
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Detalle Factura:</span> {formatearDetalleDoc(movimientoSeleccionado.detalle_factura)}
                                </p>
                                <p className="mb-0">
                                    <span className="fw-bold text-muted">Responsable:</span> {movimientoSeleccionado.usuario_nombre}
                                </p>
                            </div>

                            <div className="col-12 col-md-6 ps-md-4 border-top pt-4 pt-md-0 border-top-md-0">
                                <h6 className="fw-bold text-uppercase small text-muted mb-3">
                                    Detalle de Inventario y Valorización
                                </h6>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Artículo:</span> {movimientoSeleccionado.articulo_nombre} (ID #{movimientoSeleccionado.id_articulo})
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Cantidad Movida:</span>{' '}
                                    <strong className={cantidadSignadaSeleccionada >= 0 ? 'text-success' : 'text-danger'}>
                                        {cantidadSignadaSeleccionada > 0
                                            ? `+${cantidadSignadaSeleccionada}`
                                            : cantidadSignadaSeleccionada}{' '}
                                        unidades
                                    </strong>
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Stock Resultante:</span>{' '}
                                    <strong>{movimientoSeleccionado.stock_resultante} unidades</strong>
                                </p>
                                <p className="mb-2">
                                    <span className="fw-bold text-muted">Costo Unitario:</span>{' '}
                                    {formatearCLP(movimientoSeleccionado.costo_unitario)}
                                </p>
                                <p className="mb-0">
                                    <span className="fw-bold text-muted">Valorización del Movimiento:</span>{' '}
                                    <strong className="text-dark">
                                        {formatearCLP(
                                            Math.abs(cantidadSignadaSeleccionada) * movimientoSeleccionado.costo_unitario
                                        )}
                                    </strong>
                                </p>
                            </div>
                        </div>

                        <hr className="my-4 opacity-25" />

                        <div className="bg-light p-3 rounded-3 border">
                            <span className="fw-bold text-muted small d-block mb-1">Observación / Detalle de Auditoría:</span>
                            <p className="mb-0 small text-dark">
                                {movimientoSeleccionado.observacion || 'Sin observaciones registradas.'}
                            </p>
                        </div>

                        {/* Pie de firma visible al exportar a PDF */}
                        <div className="d-none d-print-flex justify-content-between mt-5 pt-4 small text-muted">
                            <div className="text-center" style={{ width: '40%', borderTop: '1px solid #999', paddingTop: '8px' }}>
                                Firma Responsable ({movimientoSeleccionado.usuario_nombre})
                            </div>
                            <div className="text-center" style={{ width: '40%', borderTop: '1px solid #999', paddingTop: '8px' }}>
                                V°B° Supervisión / Bodega FYAG
                            </div>
                        </div>
                    </div>

                    {/* Pie inferior con botón de exportación bien alineado */}
                    <div className="d-flex justify-content-end px-4 px-md-5 py-3 bg-light border-top d-print-none">
                        <button
                            type="button"
                            onClick={() => handleImprimir('ficha')}
                            className="btn text-white rounded-pill px-4 fw-semibold"
                            style={{ backgroundColor: '#2b3d52', minHeight: '42px' }}
                        >
                            <i className="bi bi-file-earmark-pdf me-2"></i> Exportar PDF / Imprimir
                        </button>
                    </div>
                </div>
            )}
        </div>
    );
}