import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';
import ModalJustificacion from './ModalJustificacion';

export default function Inventario() {
    const navigate = useNavigate();
    const [items, setItems] = useState([]);
    const [categorias, setCategorias] = useState([]);
    const [ubicaciones, setUbicaciones] = useState([]);
    const [busqueda, setBusqueda] = useState('');
    const [cargando, setCargando] = useState(true);
    const [aviso, setAviso] = useState(null);

    // Estado para editar artículo y modal de justificación
    const [itemEditando, setItemEditando] = useState(null);
    const [solicitudJustificacion, setSolicitudJustificacion] = useState(null);

    const cargarInventario = useCallback(async () => {
        setCargando(true);
        try {
            const [resInv, resCat, resUb] = await Promise.all([
                apiFetch('/inventario/items/'),
                apiFetch('/categorias/'),
                apiFetch('/ubicaciones/'),
            ]);
            setItems(Array.isArray(resInv?.items) ? resInv.items : []);
            setCategorias(Array.isArray(resCat?.categorias) ? resCat.categorias : []);
            setUbicaciones(Array.isArray(resUb?.ubicaciones) ? resUb.ubicaciones : []);
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al cargar inventario.' });
        } finally {
            setCargando(false);
        }
    }, []);

    useEffect(() => {
        cargarInventario();
    }, [cargarInventario]);

    const abrirEditar = (art) => {
        setItemEditando({
            id_articulo: art.id_articulo || art.id,
            nombre: art.nombre || '',
            sku: art.sku || art.codigo_de_barras || '',
            stock: art.stock ?? art.stock_actual ?? 0,
            stock_critico: art.stock_critico ?? 5,
            precio: art.precio ?? 0,
            unidad_de_medida: art.unidad_de_medida || art.unidad || 'unidad',
            id_categoria: art.id_categoria || '',
            id_ubicacion: art.id_ubicacion || '',
        });
    };

    // MODIFICAR ARTÍCULO (envuelto en ModalJustificacion)
    const handleConfirmarEdicion = (e) => {
        e.preventDefault();
        const snap = { ...itemEditando };
        setItemEditando(null);

        setSolicitudJustificacion({
            tipo: 'modificacion',
            entidadLabel: 'Artículo de Inventario',
            nombreItem: `${snap.nombre} (SKU: ${snap.sku})`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/inventario/items/${snap.id_articulo}/`, {
                    method: 'PUT',
                    body: JSON.stringify({
                        nombre: snap.nombre,
                        sku: snap.sku,
                        stock: Number(snap.stock),
                        stock_critico: Number(snap.stock_critico),
                        precio: Number(snap.precio),
                        unidad_de_medida: snap.unidad_de_medida,
                        id_categoria: snap.id_categoria ? Number(snap.id_categoria) : null,
                        id_ubicacion: snap.id_ubicacion ? Number(snap.id_ubicacion) : null,
                        justificacion,
                    }),
                });
                await cargarInventario();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Artículo actualizado correctamente.',
                });
            },
        });
    };

    // ELIMINAR ARTÍCULO (envuelto en ModalJustificacion)
    const handleSolicitarEliminar = (art) => {
        const idArt = art.id_articulo || art.id;
        setSolicitudJustificacion({
            tipo: 'eliminacion',
            entidadLabel: 'Artículo de Inventario',
            nombreItem: `${art.nombre} (SKU: ${art.sku || art.codigo_de_barras || 'S/C'})`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/inventario/items/${idArt}/`, {
                    method: 'DELETE',
                    body: JSON.stringify({ justificacion }),
                });
                await cargarInventario();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Artículo eliminado correctamente.',
                });
            },
        });
    };

    const filtrados = items.filter((art) => {
        const q = busqueda.toLowerCase();
        return (
            !q ||
            (art.nombre || '').toLowerCase().includes(q) ||
            (art.sku || art.codigo_de_barras || '').toLowerCase().includes(q) ||
            (art.ubicacion || '').toLowerCase().includes(q)
        );
    });

    return (
        <div className="container py-4">
            <div className="d-flex flex-wrap justify-content-between align-items-center mb-4 gap-2">
                <div>
                    <h2 className="fw-bold text-dark mb-1">Ver Inventario</h2>
                    <p className="text-muted small mb-0">
                        La edición o eliminación de artículos requiere justificación obligatoria y autorización del Administrador.
                    </p>
                </div>
                <button className="btn btn-outline-secondary rounded-pill px-4" onClick={() => navigate(-1)}>
                    Volver
                </button>
            </div>

            {aviso && (
                <div className={`alert alert-${aviso.tipo} alert-dismissible fade show`} role="alert">
                    {aviso.mensaje}
                    <button type="button" className="btn-close" onClick={() => setAviso(null)}></button>
                </div>
            )}

            <div className="card border-0 shadow-sm mb-3" style={{ borderRadius: '16px' }}>
                <div className="card-body">
                    <input
                        type="text"
                        className="form-control bg-light"
                        placeholder="Buscar artículo por nombre, código de barras / SKU o ubicación..."
                        value={busqueda}
                        onChange={(e) => setBusqueda(e.target.value)}
                    />
                </div>
            </div>

            <div className="card border-0 shadow-sm" style={{ borderRadius: '16px', overflow: 'hidden' }}>
                <div className="table-responsive">
                    <table className="table table-hover align-middle mb-0">
                        <thead className="table-light">
                            <tr>
                                <th>SKU</th>
                                <th>Artículo</th>
                                <th>Categoría</th>
                                <th>Ubicación</th>
                                <th>Stock</th>
                                <th>Precio</th>
                                <th className="text-end">Acciones</th>
                            </tr>
                        </thead>
                        <tbody>
                            {cargando ? (
                                <tr>
                                    <td colSpan="7" className="text-center py-4 text-muted">Cargando inventario...</td>
                                </tr>
                            ) : filtrados.length === 0 ? (
                                <tr>
                                    <td colSpan="7" className="text-center py-4 text-muted">No hay artículos en inventario.</td>
                                </tr>
                            ) : (
                                filtrados.map((art) => {
                                    const stock = art.stock ?? art.stock_actual ?? 0;
                                    const critico = art.stock_critico ?? 5;
                                    return (
                                        <tr key={art.id_articulo || art.id}>
                                            <td className="fw-mono small">{art.sku || art.codigo_de_barras}</td>
                                            <td className="fw-semibold">{art.nombre}</td>
                                            <td>{art.categoria || '-'}</td>
                                            <td>{art.ubicacion || '-'}</td>
                                            <td>
                                                <span className={`badge ${stock <= critico ? 'bg-danger' : 'bg-success'}`}>
                                                    {stock} {art.unidad_de_medida || art.unidad || 'un.'}
                                                </span>
                                            </td>
                                            <td>${Number(art.precio || 0).toLocaleString('es-CL')}</td>
                                            <td className="text-end">
                                                <button
                                                    className="btn btn-sm btn-outline-primary rounded-pill me-2 px-3"
                                                    onClick={() => abrirEditar(art)}
                                                >
                                                    Editar
                                                </button>
                                                <button
                                                    className="btn btn-sm btn-outline-danger rounded-pill px-3"
                                                    onClick={() => handleSolicitarEliminar(art)}
                                                >
                                                    Eliminar
                                                </button>
                                            </td>
                                        </tr>
                                    );
                                })
                            )}
                        </tbody>
                    </table>
                </div>
            </div>

            {/* MODAL EDITAR ARTÍCULO */}
            {itemEditando && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0,0,0,0.5)', zIndex: 1050 }}>
                    <div className="modal-dialog modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header text-white px-4 py-3" style={{ backgroundColor: '#2b3d52' }}>
                                <h5 className="modal-title fw-semibold">Editar Artículo</h5>
                                <button type="button" className="btn-close btn-close-white" onClick={() => setItemEditando(null)}></button>
                            </div>
                            <form onSubmit={handleConfirmarEdicion}>
                                <div className="modal-body p-4">
                                    <div className="mb-3">
                                        <label className="form-label small fw-semibold">Nombre *</label>
                                        <input
                                            type="text"
                                            required
                                            className="form-control bg-light"
                                            value={itemEditando.nombre}
                                            onChange={(e) => setItemEditando({ ...itemEditando, nombre: e.target.value })}
                                        />
                                    </div>
                                    <div className="row g-2 mb-3">
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Código / SKU *</label>
                                            <input
                                                type="text"
                                                required
                                                className="form-control bg-light"
                                                value={itemEditando.sku}
                                                onChange={(e) => setItemEditando({ ...itemEditando, sku: e.target.value })}
                                            />
                                        </div>
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Precio Neto</label>
                                            <input
                                                type="number"
                                                min="0"
                                                className="form-control bg-light"
                                                value={itemEditando.precio}
                                                onChange={(e) => setItemEditando({ ...itemEditando, precio: e.target.value })}
                                            />
                                        </div>
                                    </div>
                                    <div className="row g-2 mb-3">
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Stock Actual</label>
                                            <input
                                                type="number"
                                                min="0"
                                                className="form-control bg-light"
                                                value={itemEditando.stock}
                                                onChange={(e) => setItemEditando({ ...itemEditando, stock: e.target.value })}
                                            />
                                        </div>
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Stock Crítico</label>
                                            <input
                                                type="number"
                                                min="0"
                                                className="form-control bg-light"
                                                value={itemEditando.stock_critico}
                                                onChange={(e) => setItemEditando({ ...itemEditando, stock_critico: e.target.value })}
                                            />
                                        </div>
                                    </div>
                                    <div className="row g-2">
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Categoría</label>
                                            <select
                                                className="form-select bg-light"
                                                value={itemEditando.id_categoria}
                                                onChange={(e) => setItemEditando({ ...itemEditando, id_categoria: e.target.value })}
                                            >
                                                <option value="">Sin cambio</option>
                                                {categorias.map((c) => (
                                                    <option key={c.id_categoria || c.id} value={c.id_categoria || c.id}>
                                                        {c.nombre}
                                                    </option>
                                                ))}
                                            </select>
                                        </div>
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Ubicación</label>
                                            <select
                                                className="form-select bg-light"
                                                value={itemEditando.id_ubicacion}
                                                onChange={(e) => setItemEditando({ ...itemEditando, id_ubicacion: e.target.value })}
                                            >
                                                <option value="">Sin cambio</option>
                                                {ubicaciones.map((u) => (
                                                    <option key={u.id_ubicacion || u.id} value={u.id_ubicacion || u.id}>
                                                        {u.bodega} {u.detalle ? `- ${u.detalle}` : ''}
                                                    </option>
                                                ))}
                                            </select>
                                        </div>
                                    </div>
                                </div>
                                <div className="modal-footer bg-light px-4 py-3">
                                    <button type="button" className="btn btn-outline-secondary rounded-pill px-4" onClick={() => setItemEditando(null)}>
                                        Cancelar
                                    </button>
                                    <button type="submit" className="btn text-white rounded-pill px-4 fw-semibold" style={{ backgroundColor: '#2b3d52' }}>
                                        Continuar a Justificación
                                    </button>
                                </div>
                            </form>
                        </div>
                    </div>
                </div>
            )}

            {/* MODAL DE JUSTIFICACIÓN OBLIGATORIA */}
            <ModalJustificacion
                solicitud={solicitudJustificacion}
                onCerrar={() => setSolicitudJustificacion(null)}
            />
        </div>
    );
}