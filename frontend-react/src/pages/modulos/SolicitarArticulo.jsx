import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';

export default function SolicitarArticulo() {
    const navigate = useNavigate();

    const [obras, setObras] = useState([]);
    const [articulos, setArticulos] = useState([]);
    const [solicitudesRecientes, setSolicitudesRecientes] = useState([]);
    const [totalSolicitudes, setTotalSolicitudes] = useState(0);
    const [cargandoHistorial, setCargandoHistorial] = useState(true);
    const [errorCarga, setErrorCarga] = useState('');
    const [aviso, setAviso] = useState(null);
    const [enviando, setEnviando] = useState(false);

    // Estado de la cabecera
    const [idObra, setIdObra] = useState('');
    const [comentarios, setComentarios] = useState('');

    // Estado para agregar ítems al detalle
    const [idArticuloActual, setIdArticuloActual] = useState('');
    const [cantidadActual, setCantidadActual] = useState('');
    const [detalles, setDetalles] = useState([]);

    // Paginación del historial
    const [paginaActual, setPaginaActual] = useState(1);
    const [porPagina, setPorPagina] = useState(10);

    const cargarSolicitudes = useCallback(async () => {
        setCargandoHistorial(true);
        try {
            const data = await apiFetch('/solicitudes/');
            const lista = Array.isArray(data) ? data : (data.solicitudes || data.results || []);
            const ordenadas = [...lista].sort((a, b) => {
                const idA = Number(a.id_solicitud ?? a.id ?? 0);
                const idB = Number(b.id_solicitud ?? b.id ?? 0);
                if (idB !== idA) return idB - idA;
                return Number(b.id_detalle ?? 0) - Number(a.id_detalle ?? 0);
            });
            setSolicitudesRecientes(ordenadas);
            setTotalSolicitudes(typeof data?.total === 'number' ? data.total : ordenadas.length);
        } catch (err) {
            console.error('Error al cargar historial de solicitudes:', err.message);
        } finally {
            setCargandoHistorial(false);
        }
    }, []);

    useEffect(() => {
        apiFetch('/obras/')
            .then((data) => {
                const lista = Array.isArray(data) ? data : (data.obras || []);
                setObras(
                    lista.map((o, idx) => ({
                        id_obra: o.id_obra ?? o.id ?? idx + 1,
                        nombre: o.nombre ?? `Obra #${o.id_obra ?? o.id ?? idx + 1}`,
                        estado: o.estado ?? ''
                    }))
                );
            })
            .catch((err) => {
                console.error('Error al cargar obras en SolicitarArticulo:', err.message);
                setErrorCarga((prev) => prev || 'No se pudieron cargar las obras desde el servidor.');
            });

        apiFetch('/inventario/items/')
            .then((data) => {
                const lista = Array.isArray(data) ? data : (data.items || []);
                setArticulos(
                    lista.map((item, idx) => ({
                        id_articulo: item.id_articulo ?? item.id ?? idx + 1,
                        sku: item.sku ?? item.codigo_de_barras ?? `SKU-${idx + 1}`,
                        nombre: item.nombre ?? 'Sin nombre',
                        stock_actual: Number(item.stock_actual ?? item.stock ?? 0),
                        unidad_de_medida: item.unidad_de_medida ?? 'Unidad'
                    }))
                );
            })
            .catch((err) => {
                console.error('Error al cargar inventario en SolicitarArticulo:', err.message);
                setErrorCarga((prev) => prev || 'No se pudieron cargar los artículos desde el servidor.');
            });

        cargarSolicitudes();
    }, [cargarSolicitudes]);

    const handleAgregarArticulo = () => {
        setAviso(null);
        if (!idArticuloActual) {
            setAviso({ tipo: 'warning', mensaje: 'Seleccione un artículo.' });
            return;
        }

        const cantNum = parseInt(cantidadActual, 10);
        if (!cantNum || cantNum <= 0) {
            setAviso({ tipo: 'warning', mensaje: 'Ingrese una cantidad válida mayor a 0.' });
            return;
        }

        const articuloEncontrado = articulos.find(
            (art) => String(art.id_articulo) === String(idArticuloActual)
        );
        if (!articuloEncontrado) return;

        const existe = detalles.find((item) => item.id_articulo === articuloEncontrado.id_articulo);
        if (existe) {
            setDetalles((prev) =>
                prev.map((item) =>
                    item.id_articulo === articuloEncontrado.id_articulo
                        ? { ...item, cantidad: item.cantidad + cantNum }
                        : item
                )
            );
        } else {
            setDetalles((prev) => [
                ...prev,
                {
                    id_articulo: articuloEncontrado.id_articulo,
                    sku: articuloEncontrado.sku,
                    nombre: articuloEncontrado.nombre,
                    unidad_de_medida: articuloEncontrado.unidad_de_medida,
                    cantidad: cantNum
                }
            ]);
        }

        setIdArticuloActual('');
        setCantidadActual('');
    };

    const handleQuitarArticulo = (id_articulo) => {
        setDetalles((prev) => prev.filter((item) => item.id_articulo !== id_articulo));
        if (aviso) setAviso(null);
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setAviso(null);

        if (!idObra) {
            setAviso({ tipo: 'warning', mensaje: 'Debe seleccionar una obra de destino.' });
            return;
        }

        if (detalles.length === 0) {
            setAviso({ tipo: 'warning', mensaje: 'Debe agregar al menos un artículo a la solicitud.' });
            return;
        }

        const obraSeleccionada = obras.find((o) => String(o.id_obra) === String(idObra));
        const textoObservacion = `Obra #OB-${idObra}${obraSeleccionada ? ` (${obraSeleccionada.nombre})` : ''}${comentarios.trim() ? ` - ${comentarios.trim()}` : ''}`;

        setEnviando(true);
        try {
            for (const item of detalles) {
                await apiFetch('/solicitudes/', {
                    method: 'POST',
                    body: JSON.stringify({
                        id_obra: Number(idObra),
                        sku: item.sku,
                        cantidad: item.cantidad,
                        observacion: textoObservacion
                    })
                });
            }

            await cargarSolicitudes();
            setPaginaActual(1);

            setAviso({ tipo: 'success', mensaje: 'Solicitud enviada correctamente al servidor.' });
            setIdObra('');
            setComentarios('');
            setDetalles([]);
        } catch (err) {
            console.error('Error al enviar solicitud al backend:', err.message);
            setAviso({
                tipo: 'danger',
                mensaje: `Error al enviar la solicitud: ${err?.message || 'No se pudo comunicar con el servidor.'}`
            });
        } finally {
            setEnviando(false);
        }
    };

    const obtenerInfoArticulo = (sol) => {
        const encontrado = articulos.find(
            (art) => Number(art.id_articulo) === Number(sol.id_articulo)
        );
        return {
            sku: sol.sku || encontrado?.sku || (sol.id_articulo ? `ART-${sol.id_articulo}` : '—'),
            nombre: sol.articulo || encontrado?.nombre || 'Artículo sin nombre'
        };
    };

    const obtenerBadgeEstado = (estadoCrudo) => {
        const estado = String(estadoCrudo || 'PENDIENTE').toUpperCase();
        if (estado.includes('APROB')) {
            return <span className="badge bg-success rounded-pill">{estado}</span>;
        }
        if (estado.includes('RECHAZ')) {
            return <span className="badge bg-danger rounded-pill">{estado}</span>;
        }
        return <span className="badge bg-warning text-dark rounded-pill">{estado}</span>;
    };

    // Cálculos de paginación
    const totalRegistros = solicitudesRecientes.length;
    const totalPaginas = Math.max(1, Math.ceil(totalRegistros / porPagina));
    const paginaSegura = Math.min(paginaActual, totalPaginas);
    const indiceInicio = (paginaSegura - 1) * porPagina;
    const indiceFin = Math.min(indiceInicio + porPagina, totalRegistros);
    const solicitudesPaginadas = solicitudesRecientes.slice(indiceInicio, indiceFin);

    const handleCambiarPorPagina = (e) => {
        setPorPagina(Number(e.target.value));
        setPaginaActual(1);
    };

    return (
        <div className="container-xl mt-5 mb-5">
            <div className="shadow-lg" style={{ borderRadius: '25px', overflow: 'hidden', maxWidth: '1000px', margin: '0 auto' }}>
                <div className="d-flex flex-column flex-md-row justify-content-between align-items-center p-4 px-5" style={{ backgroundColor: '#2b3d52', color: 'white' }}>
                    <div className="d-flex align-items-center mb-3 mb-md-0">
                        <img src="/img/logo-fyag.png" alt="Logo FYAG" style={{ height: '60px', objectFit: 'contain' }} />
                        <div className="ms-4">
                            <h3 className="mb-0 fw-semibold">Solicitar Artículo</h3>
                            <span className="small opacity-75">Requerimiento de materiales e insumos para obras</span>
                        </div>
                    </div>
                    <div>
                        <button type="button" onClick={() => navigate(-1)} className="btn btn-outline-light rounded-pill px-4 fw-semibold">
                            Volver al menú
                        </button>
                    </div>
                </div>

                <div className="bg-white p-4 p-md-5 border-top-0">
                    {errorCarga && (
                        <div className="alert alert-warning mb-4" role="alert">
                            {errorCarga}
                        </div>
                    )}

                    {aviso && (
                        <div
                            className={`alert alert-${aviso.tipo} alert-dismissible fade show rounded-3 shadow-sm mb-4 d-flex justify-content-between align-items-center`}
                            role="alert"
                        >
                            <div>
                                <i
                                    className={`bi me-2 ${
                                        aviso.tipo === 'success'
                                            ? 'bi-check-circle-fill'
                                            : aviso.tipo === 'warning'
                                            ? 'bi-exclamation-triangle-fill'
                                            : 'bi-x-circle-fill'
                                    }`}
                                ></i>
                                <span>{aviso.mensaje}</span>
                            </div>
                            <button
                                type="button"
                                className="btn-close"
                                aria-label="Cerrar"
                                onClick={() => setAviso(null)}
                            ></button>
                        </div>
                    )}

                    <form onSubmit={handleSubmit}>
                        {/* Cabecera de la Solicitud: Obra destino */}
                        <div className="row g-4 mb-4">
                            <div className="col-12">
                                <label className="form-label fw-semibold text-muted small">Proyecto / Obra Destino</label>
                                <select
                                    required
                                    disabled={enviando}
                                    value={idObra}
                                    onChange={(e) => {
                                        setIdObra(e.target.value);
                                        if (aviso) setAviso(null);
                                    }}
                                    className="form-select form-select-lg shadow-sm border-light bg-light text-muted"
                                >
                                    <option value="">Seleccione una obra...</option>
                                    {obras.map((obra) => (
                                        <option key={obra.id_obra} value={obra.id_obra}>
                                            #OB-{obra.id_obra} - {obra.nombre}
                                        </option>
                                    ))}
                                </select>
                            </div>
                        </div>

                        {/* Sección para agregar múltiples artículos */}
                        <div className="p-4 rounded-4 bg-light border mb-4">
                            <h6 className="fw-bold mb-3" style={{ color: '#2b3d52' }}>
                                Artículos de la Solicitud
                            </h6>
                            <div className="row g-3 align-items-end">
                                <div className="col-12 col-md-6">
                                    <label className="form-label fw-semibold text-muted small">Artículo Requerido</label>
                                    <select
                                        disabled={enviando}
                                        value={idArticuloActual}
                                        onChange={(e) => {
                                            setIdArticuloActual(e.target.value);
                                            if (aviso) setAviso(null);
                                        }}
                                        className="form-select form-select-lg shadow-sm border-0 bg-white text-muted"
                                    >
                                        <option value="">Seleccione un artículo...</option>
                                        {articulos.map((art) => (
                                            <option key={art.id_articulo} value={art.id_articulo}>
                                                {art.nombre} — SKU: {art.sku} (Stock: {art.stock_actual} {art.unidad_de_medida})
                                            </option>
                                        ))}
                                    </select>
                                </div>
                                <div className="col-12 col-md-3">
                                    <label className="form-label fw-semibold text-muted small">Cantidad</label>
                                    <input
                                        type="number"
                                        min="1"
                                        disabled={enviando}
                                        value={cantidadActual}
                                        onChange={(e) => {
                                            setCantidadActual(e.target.value);
                                            if (aviso) setAviso(null);
                                        }}
                                        className="form-control form-control-lg shadow-sm border-0 bg-white"
                                        placeholder="Ej: 5"
                                    />
                                </div>
                                <div className="col-12 col-md-3 d-grid">
                                    <button
                                        type="button"
                                        disabled={enviando}
                                        onClick={handleAgregarArticulo}
                                        className="btn btn-lg btn-outline-primary fw-semibold shadow-sm bg-white"
                                    >
                                        <i className="bi bi-plus-circle me-2"></i>Agregar
                                    </button>
                                </div>
                            </div>

                            {/* Lista de artículos agregados */}
                            {detalles.length > 0 && (
                                <div className="table-responsive mt-4 bg-white rounded border shadow-sm">
                                    <table className="table table-hover align-middle mb-0">
                                        <thead style={{ backgroundColor: '#f4f6f8', color: '#2b3d52' }}>
                                            <tr>
                                                <th className="py-2 px-3">SKU</th>
                                                <th className="py-2">Artículo</th>
                                                <th className="py-2 text-center">Cantidad</th>
                                                <th className="py-2 text-center">Quitar</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {detalles.map((item) => (
                                                <tr key={item.id_articulo}>
                                                    <td className="px-3 text-muted fw-semibold">{item.sku}</td>
                                                    <td className="fw-semibold">{item.nombre}</td>
                                                    <td className="text-center fw-bold">
                                                        {item.cantidad}{' '}
                                                        <span className="fw-normal text-muted small">{item.unidad_de_medida}</span>
                                                    </td>
                                                    <td className="text-center">
                                                        <button
                                                            type="button"
                                                            disabled={enviando}
                                                            onClick={() => handleQuitarArticulo(item.id_articulo)}
                                                            className="btn btn-sm btn-outline-danger"
                                                            title="Quitar artículo"
                                                        >
                                                            <i className="bi bi-trash"></i>
                                                        </button>
                                                    </td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </div>

                        {/* Comentarios */}
                        <div className="row g-4 mb-4">
                            <div className="col-12">
                                <label className="form-label fw-semibold text-muted small">
                                    Comentarios / Justificación ({comentarios.length}/500)
                                </label>
                                <textarea
                                    maxLength={500}
                                    disabled={enviando}
                                    value={comentarios}
                                    onChange={(e) => setComentarios(e.target.value)}
                                    className="form-control shadow-sm border-light bg-light"
                                    rows="3"
                                    placeholder="Explique brevemente el motivo del requerimiento..."
                                ></textarea>
                            </div>
                        </div>

                        <div className="d-flex justify-content-end mt-4">
                            <button
                                type="submit"
                                disabled={enviando}
                                className="btn px-5 py-3 fw-bold text-white shadow-sm"
                                style={{ backgroundColor: '#2b3d52', borderRadius: '12px' }}
                            >
                                {enviando ? 'Enviando...' : 'Enviar Solicitud'}
                            </button>
                        </div>
                    </form>

                    {/* Historial paginado de solicitudes registradas en el backend */}
                    <div className="mt-5 pt-4 border-top">
                        <div className="d-flex flex-column flex-sm-row justify-content-between align-items-sm-center gap-2 mb-3">
                            <h6 className="fw-bold mb-0" style={{ color: '#2b3d52' }}>
                                Solicitudes Recientes ({totalSolicitudes})
                            </h6>
                            {totalRegistros > 0 && (
                                <div className="d-flex align-items-center gap-2">
                                    <label htmlFor="selectorPorPagina" className="small text-muted mb-0">
                                        Mostrar:
                                    </label>
                                    <select
                                        id="selectorPorPagina"
                                        value={porPagina}
                                        onChange={handleCambiarPorPagina}
                                        className="form-select form-select-sm bg-light"
                                        style={{ width: 'auto' }}
                                    >
                                        <option value={10}>10</option>
                                        <option value={15}>15</option>
                                        <option value={25}>25</option>
                                        <option value={50}>50</option>
                                    </select>
                                    <span className="small text-muted">por página</span>
                                </div>
                            )}
                        </div>

                        {cargandoHistorial ? (
                            <p className="text-muted small mb-0">Cargando solicitudes recientes...</p>
                        ) : totalRegistros === 0 ? (
                            <p className="text-muted small mb-0">No hay solicitudes registradas todavía.</p>
                        ) : (
                            <>
                                <div className="table-responsive rounded border shadow-sm">
                                    <table className="table table-sm table-hover align-middle mb-0">
                                        <thead style={{ backgroundColor: '#f4f6f8', color: '#2b3d52' }}>
                                            <tr>
                                                <th className="py-2 px-3">ID</th>
                                                <th className="py-2">Artículo / SKU</th>
                                                <th className="py-2 text-center">Cantidad</th>
                                                <th className="py-2">Observación</th>
                                                <th className="py-2 text-center">Estado</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {solicitudesPaginadas.map((sol, idx) => {
                                                const idSolicitud = sol.id_solicitud ?? sol.id ?? '—';
                                                const infoArt = obtenerInfoArticulo(sol);
                                                const textoObs = (sol.observacion || sol.comentarios || '').trim() || 'Sin observación';

                                                return (
                                                    <tr key={`${idSolicitud}-${sol.id_detalle ?? idx}`}>
                                                        <td className="px-3 text-muted small fw-semibold">
                                                            #{idSolicitud}
                                                        </td>
                                                        <td className="small">
                                                            <div className="fw-semibold text-dark">{infoArt.nombre}</div>
                                                            <div className="text-muted" style={{ fontSize: '0.75rem' }}>
                                                                SKU: {infoArt.sku}
                                                            </div>
                                                        </td>
                                                        <td className="text-center fw-bold">{sol.cantidad ?? 0}</td>
                                                        <td className="small text-muted">{textoObs}</td>
                                                        <td className="text-center">
                                                            {obtenerBadgeEstado(sol.estado)}
                                                        </td>
                                                    </tr>
                                                );
                                            })}
                                        </tbody>
                                    </table>
                                </div>

                                {/* Controles de paginación */}
                                <div className="d-flex flex-column flex-sm-row justify-content-between align-items-center gap-2 mt-3">
                                    <span className="small text-muted">
                                        Mostrando {indiceInicio + 1}–{indiceFin} de {totalRegistros} registros (Página {paginaSegura} de {totalPaginas})
                                    </span>
                                    <nav aria-label="Paginación de solicitudes recientes">
                                        <ul className="pagination pagination-sm mb-0">
                                            <li className={`page-item ${paginaSegura === 1 ? 'disabled' : ''}`}>
                                                <button
                                                    type="button"
                                                    className="page-link"
                                                    onClick={() => setPaginaActual((p) => Math.max(1, p - 1))}
                                                >
                                                    Anterior
                                                </button>
                                            </li>
                                            {Array.from({ length: totalPaginas }, (_, i) => i + 1).map((num) => (
                                                <li key={num} className={`page-item ${num === paginaSegura ? 'active' : ''}`}>
                                                    <button
                                                        type="button"
                                                        className="page-link"
                                                        onClick={() => setPaginaActual(num)}
                                                        style={
                                                            num === paginaSegura
                                                                ? { backgroundColor: '#2b3d52', borderColor: '#2b3d52' }
                                                                : {}
                                                        }
                                                    >
                                                        {num}
                                                    </button>
                                                </li>
                                            ))}
                                            <li className={`page-item ${paginaSegura === totalPaginas ? 'disabled' : ''}`}>
                                                <button
                                                    type="button"
                                                    className="page-link"
                                                    onClick={() => setPaginaActual((p) => Math.min(totalPaginas, p + 1))}
                                                >
                                                    Siguiente
                                                </button>
                                            </li>
                                        </ul>
                                    </nav>
                                </div>
                            </>
                        )}
                    </div>
                </div>
            </div>
        </div>
    );
}