import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';
import ModalJustificacion from './ModalJustificacion';

export default function GestionCatalogos() {
    const navigate = useNavigate();
    const [categorias, setCategorias] = useState([]);
    const [ubicaciones, setUbicaciones] = useState([]);
    const [nuevaCategoria, setNuevaCategoria] = useState('');
    const [nuevaBodega, setNuevaBodega] = useState({ bodega: '', detalle: '' });
    const [aviso, setAviso] = useState(null);

    // Modales de edición
    const [editCat, setEditCat] = useState(null); // { id_categoria, nombre }
    const [editBodega, setEditBodega] = useState(null); // { id_ubicacion, bodega, detalle }
    const [solicitudJustificacion, setSolicitudJustificacion] = useState(null);

    const cargarCatalogos = useCallback(async () => {
        try {
            const [resCat, resUb] = await Promise.all([
                apiFetch('/categorias/'),
                apiFetch('/ubicaciones/'),
            ]);
            setCategorias(Array.isArray(resCat?.categorias) ? resCat.categorias : []);
            setUbicaciones(Array.isArray(resUb?.ubicaciones) ? resUb.ubicaciones : []);
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al cargar catálogos.' });
        }
    }, []);

    useEffect(() => {
        cargarCatalogos();
    }, [cargarCatalogos]);

    // --- CATEGORÍAS ---
    const handleCrearCategoria = async (e) => {
        e.preventDefault();
        if (!nuevaCategoria.trim()) return;
        try {
            await apiFetch('/categorias/', {
                method: 'POST',
                body: JSON.stringify({ nombre: nuevaCategoria.trim() }),
            });
            setNuevaCategoria('');
            setAviso({ tipo: 'success', mensaje: 'Categoría creada correctamente.' });
            await cargarCatalogos();
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al crear categoría.' });
        }
    };

    const handleConfirmarEdicionCategoria = (e) => {
        e.preventDefault();
        const snap = { ...editCat };
        setEditCat(null);

        setSolicitudJustificacion({
            tipo: 'modificacion',
            entidadLabel: 'Categoría',
            nombreItem: snap.nombre,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/categorias/${snap.id_categoria}/`, {
                    method: 'PUT',
                    body: JSON.stringify({ nombre: snap.nombre, justificacion }),
                });
                await cargarCatalogos();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Categoría actualizada correctamente.',
                });
            },
        });
    };

    const handleEliminarCategoria = (cat) => {
        const idCat = cat.id_categoria || cat.id;
        setSolicitudJustificacion({
            tipo: 'eliminacion',
            entidadLabel: 'Categoría',
            nombreItem: cat.nombre,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/categorias/${idCat}/`, {
                    method: 'DELETE',
                    body: JSON.stringify({ justificacion }),
                });
                await cargarCatalogos();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Categoría eliminada correctamente.',
                });
            },
        });
    };

    // --- BODEGAS / UBICACIONES ---
    const handleCrearBodega = async (e) => {
        e.preventDefault();
        if (!nuevaBodega.bodega.trim()) return;
        try {
            await apiFetch('/ubicaciones/', {
                method: 'POST',
                body: JSON.stringify(nuevaBodega),
            });
            setNuevaBodega({ bodega: '', detalle: '' });
            setAviso({ tipo: 'success', mensaje: 'Bodega / Ubicación creada correctamente.' });
            await cargarCatalogos();
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al crear ubicación.' });
        }
    };

    const handleConfirmarEdicionBodega = (e) => {
        e.preventDefault();
        const snap = { ...editBodega };
        setEditBodega(null);

        setSolicitudJustificacion({
            tipo: 'modificacion',
            entidadLabel: 'Bodega / Ubicación',
            nombreItem: `${snap.bodega} ${snap.detalle ? `- ${snap.detalle}` : ''}`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/ubicaciones/${snap.id_ubicacion}/`, {
                    method: 'PUT',
                    body: JSON.stringify({
                        bodega: snap.bodega,
                        detalle: snap.detalle,
                        justificacion,
                    }),
                });
                await cargarCatalogos();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Bodega actualizada correctamente.',
                });
            },
        });
    };

    const handleEliminarBodega = (ub) => {
        const idUb = ub.id_ubicacion || ub.id;
        setSolicitudJustificacion({
            tipo: 'eliminacion',
            entidadLabel: 'Bodega / Ubicación',
            nombreItem: `${ub.bodega} ${ub.detalle ? `- ${ub.detalle}` : ''}`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/ubicaciones/${idUb}/`, {
                    method: 'DELETE',
                    body: JSON.stringify({ justificacion }),
                });
                await cargarCatalogos();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Bodega eliminada correctamente.',
                });
            },
        });
    };

    return (
        <div className="container py-4">
            <div className="d-flex justify-content-between align-items-center mb-4">
                <div>
                    <h2 className="fw-bold text-dark mb-1">Categorías y Bodegas</h2>
                    <p className="text-muted small mb-0">
                        Modificar o eliminar categorías o bodegas requiere justificación y autorización del Administrador.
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

            <div className="row g-4">
                {/* COLUMNA CATEGORÍAS */}
                <div className="col-lg-6">
                    <div className="card border-0 shadow-sm h-100" style={{ borderRadius: '18px' }}>
                        <div className="card-header bg-white border-0 pt-4 px-4">
                            <h5 className="fw-bold mb-3">Categorías de Artículos</h5>
                            <form onSubmit={handleCrearCategoria} className="d-flex gap-2">
                                <input
                                    type="text"
                                    className="form-control bg-light"
                                    placeholder="Nueva categoría..."
                                    value={nuevaCategoria}
                                    onChange={(e) => setNuevaCategoria(e.target.value)}
                                />
                                <button
                                    type="submit"
                                    className="btn text-white px-4 fw-semibold"
                                    style={{ backgroundColor: '#2b3d52' }}
                                >
                                    Agregar
                                </button>
                            </form>
                        </div>
                        <div className="card-body px-4">
                            <ul className="list-group list-group-flush">
                                {categorias.map((cat) => (
                                    <li
                                        key={cat.id_categoria || cat.id}
                                        className="list-group-item d-flex justify-content-between align-items-center px-0"
                                    >
                                        <span className="fw-medium">{cat.nombre}</span>
                                        <div>
                                            <button
                                                className="btn btn-sm btn-outline-primary rounded-pill me-2 px-3"
                                                onClick={() =>
                                                    setEditCat({
                                                        id_categoria: cat.id_categoria || cat.id,
                                                        nombre: cat.nombre,
                                                    })
                                                }
                                            >
                                                Editar
                                            </button>
                                            <button
                                                className="btn btn-sm btn-outline-danger rounded-pill px-3"
                                                onClick={() => handleEliminarCategoria(cat)}
                                            >
                                                Eliminar
                                            </button>
                                        </div>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    </div>
                </div>

                {/* COLUMNA BODEGAS / UBICACIONES */}
                <div className="col-lg-6">
                    <div className="card border-0 shadow-sm h-100" style={{ borderRadius: '18px' }}>
                        <div className="card-header bg-white border-0 pt-4 px-4">
                            <h5 className="fw-bold mb-3">Bodegas y Ubicaciones</h5>
                            <form onSubmit={handleCrearBodega} className="row g-2">
                                <div className="col-5">
                                    <input
                                        type="text"
                                        className="form-control bg-light"
                                        placeholder="Nombre Bodega..."
                                        value={nuevaBodega.bodega}
                                        onChange={(e) => setNuevaBodega({ ...nuevaBodega, bodega: e.target.value })}
                                    />
                                </div>
                                <div className="col-4">
                                    <input
                                        type="text"
                                        className="form-control bg-light"
                                        placeholder="Pasillo / Estante..."
                                        value={nuevaBodega.detalle}
                                        onChange={(e) => setNuevaBodega({ ...nuevaBodega, detalle: e.target.value })}
                                    />
                                </div>
                                <div className="col-3 d-grid">
                                    <button
                                        type="submit"
                                        className="btn text-white fw-semibold"
                                        style={{ backgroundColor: '#2b3d52' }}
                                    >
                                        Agregar
                                    </button>
                                </div>
                            </form>
                        </div>
                        <div className="card-body px-4">
                            <ul className="list-group list-group-flush">
                                {ubicaciones.map((ub) => (
                                    <li
                                        key={ub.id_ubicacion || ub.id}
                                        className="list-group-item d-flex justify-content-between align-items-center px-0"
                                    >
                                        <div>
                                            <div className="fw-medium">{ub.bodega}</div>
                                            {ub.detalle && <small className="text-muted">{ub.detalle}</small>}
                                        </div>
                                        <div>
                                            <button
                                                className="btn btn-sm btn-outline-primary rounded-pill me-2 px-3"
                                                onClick={() =>
                                                    setEditBodega({
                                                        id_ubicacion: ub.id_ubicacion || ub.id,
                                                        bodega: ub.bodega || '',
                                                        detalle: ub.detalle || '',
                                                    })
                                                }
                                            >
                                                Editar
                                            </button>
                                            <button
                                                className="btn btn-sm btn-outline-danger rounded-pill px-3"
                                                onClick={() => handleEliminarBodega(ub)}
                                            >
                                                Eliminar
                                            </button>
                                        </div>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    </div>
                </div>
            </div>

            {/* MODAL EDITAR CATEGORÍA */}
            {editCat && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0,0,0,0.5)', zIndex: 1050 }}>
                    <div className="modal-dialog modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header text-white px-4 py-3" style={{ backgroundColor: '#2b3d52' }}>
                                <h5 className="modal-title fw-semibold">Editar Categoría</h5>
                                <button type="button" className="btn-close btn-close-white" onClick={() => setEditCat(null)}></button>
                            </div>
                            <form onSubmit={handleConfirmarEdicionCategoria}>
                                <div className="modal-body p-4">
                                    <label className="form-label small fw-semibold">Nombre de Categoría *</label>
                                    <input
                                        type="text"
                                        required
                                        maxLength={100}
                                        className="form-control bg-light"
                                        value={editCat.nombre}
                                        onChange={(e) => setEditCat({ ...editCat, nombre: e.target.value })}
                                    />
                                </div>
                                <div className="modal-footer bg-light px-4 py-3">
                                    <button type="button" className="btn btn-outline-secondary rounded-pill px-4" onClick={() => setEditCat(null)}>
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

            {/* MODAL EDITAR BODEGA */}
            {editBodega && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0,0,0,0.5)', zIndex: 1050 }}>
                    <div className="modal-dialog modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header text-white px-4 py-3" style={{ backgroundColor: '#2b3d52' }}>
                                <h5 className="modal-title fw-semibold">Editar Bodega / Ubicación</h5>
                                <button type="button" className="btn-close btn-close-white" onClick={() => setEditBodega(null)}></button>
                            </div>
                            <form onSubmit={handleConfirmarEdicionBodega}>
                                <div className="modal-body p-4">
                                    <div className="mb-3">
                                        <label className="form-label small fw-semibold">Bodega *</label>
                                        <input
                                            type="text"
                                            required
                                            maxLength={100}
                                            className="form-control bg-light"
                                            value={editBodega.bodega}
                                            onChange={(e) => setEditBodega({ ...editBodega, bodega: e.target.value })}
                                        />
                                    </div>
                                    <div>
                                        <label className="form-label small fw-semibold">Detalle / Ubicación interna</label>
                                        <input
                                            type="text"
                                            maxLength={150}
                                            className="form-control bg-light"
                                            value={editBodega.detalle}
                                            onChange={(e) => setEditBodega({ ...editBodega, detalle: e.target.value })}
                                        />
                                    </div>
                                </div>
                                <div className="modal-footer bg-light px-4 py-3">
                                    <button type="button" className="btn btn-outline-secondary rounded-pill px-4" onClick={() => setEditBodega(null)}>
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