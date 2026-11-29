import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';
import ModalJustificacion from './ModalJustificacion';

export default function GestionProveedores() {
    const navigate = useNavigate();
    const [proveedores, setProveedores] = useState([]);
    const [busqueda, setBusqueda] = useState('');
    const [cargando, setCargando] = useState(true);
    const [aviso, setAviso] = useState(null);

    // Modales Crear / Editar y Justificación
    const [modalForm, setModalForm] = useState({ abierto: false, modo: 'crear', id: null });
    const [formData, setFormData] = useState({
        razon_social: '',
        rut: '',
        correo_electronico: '',
        telefono: '',
        direccion: '',
    });
    const [solicitudJustificacion, setSolicitudJustificacion] = useState(null);

    const cargarProveedores = useCallback(async () => {
        setCargando(true);
        try {
            const res = await apiFetch('/proveedores/');
            const lista = Array.isArray(res?.proveedores) ? res.proveedores : [];
            setProveedores(lista.filter((p) => p.activo !== false));
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al cargar proveedores.' });
        } finally {
            setCargando(false);
        }
    }, []);

    useEffect(() => {
        cargarProveedores();
    }, [cargarProveedores]);

    const abrirCrear = () => {
        setFormData({ razon_social: '', rut: '', correo_electronico: '', telefono: '', direccion: '' });
        setModalForm({ abierto: true, modo: 'crear', id: null });
    };

    const abrirEditar = (prov) => {
        setFormData({
            razon_social: prov.razon_social || '',
            rut: prov.rut || '',
            correo_electronico: prov.correo_electronico || prov.correo || '',
            telefono: prov.telefono || '',
            direccion: prov.direccion || '',
        });
        setModalForm({ abierto: true, modo: 'editar', id: prov.id_proveedor || prov.id });
    };

    // CREAR (directo) vs EDITAR (envuelto en ModalJustificacion)
    const handleGuardarFormulario = async (e) => {
        e.preventDefault();
        if (modalForm.modo === 'crear') {
            try {
                await apiFetch('/proveedores/', {
                    method: 'POST',
                    body: JSON.stringify(formData),
                });
                setModalForm({ abierto: false, modo: 'crear', id: null });
                setAviso({ tipo: 'success', mensaje: 'Proveedor registrado correctamente.' });
                await cargarProveedores();
            } catch (err) {
                setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al crear proveedor.' });
            }
            return;
        }

        // MODO EDITAR: cerramos form y pedimos justificación obligatoria
        const idTarget = modalForm.id;
        const datosSnap = { ...formData };
        setModalForm({ abierto: false, modo: 'crear', id: null });

        setSolicitudJustificacion({
            tipo: 'modificacion',
            entidadLabel: 'Proveedor',
            nombreItem: `${datosSnap.razon_social} (${datosSnap.rut})`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/proveedores/${idTarget}/`, {
                    method: 'PUT',
                    body: JSON.stringify({ ...datosSnap, justificacion }),
                });
                await cargarProveedores();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Proveedor actualizado correctamente.',
                });
            },
        });
    };

    // ELIMINAR (envuelto en ModalJustificacion)
    const handleSolicitarEliminar = (prov) => {
        const idTarget = prov.id_proveedor || prov.id;
        setSolicitudJustificacion({
            tipo: 'eliminacion',
            entidadLabel: 'Proveedor',
            nombreItem: `${prov.razon_social} (${prov.rut})`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/proveedores/${idTarget}/`, {
                    method: 'DELETE',
                    body: JSON.stringify({ justificacion }),
                });
                await cargarProveedores();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Proveedor eliminado correctamente.',
                });
            },
        });
    };

    const filtrados = proveedores.filter((p) => {
        const q = busqueda.toLowerCase();
        return (
            !q ||
            (p.razon_social || '').toLowerCase().includes(q) ||
            (p.rut || '').toLowerCase().includes(q) ||
            (p.correo_electronico || '').toLowerCase().includes(q)
        );
    });

    return (
        <div className="container py-4">
            <div className="d-flex flex-wrap justify-content-between align-items-center mb-4 gap-2">
                <div>
                    <h2 className="fw-bold text-dark mb-1">Gestión de Proveedores</h2>
                    <p className="text-muted small mb-0">
                        Toda modificación o eliminación requiere justificación obligatoria y aprobación del Administrador.
                    </p>
                </div>
                <div className="d-flex gap-2">
                    <button className="btn btn-outline-secondary rounded-pill px-3" onClick={() => navigate(-1)}>
                        Volver
                    </button>
                    <button
                        className="btn text-white rounded-pill px-4 fw-semibold"
                        style={{ backgroundColor: '#2b3d52' }}
                        onClick={abrirCrear}
                    >
                        + Nuevo Proveedor
                    </button>
                </div>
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
                        placeholder="Buscar proveedor por razón social, RUT o correo..."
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
                                <th>ID</th>
                                <th>Razón Social</th>
                                <th>RUT</th>
                                <th>Correo</th>
                                <th>Teléfono</th>
                                <th>Dirección</th>
                                <th className="text-end">Acciones</th>
                            </tr>
                        </thead>
                        <tbody>
                            {cargando ? (
                                <tr>
                                    <td colSpan="7" className="text-center py-4 text-muted">Cargando proveedores...</td>
                                </tr>
                            ) : filtrados.length === 0 ? (
                                <tr>
                                    <td colSpan="7" className="text-center py-4 text-muted">No hay proveedores registrados.</td>
                                </tr>
                            ) : (
                                filtrados.map((prov) => (
                                    <tr key={prov.id_proveedor || prov.id}>
                                        <td>#{prov.id_proveedor || prov.id}</td>
                                        <td className="fw-semibold">{prov.razon_social}</td>
                                        <td>{prov.rut}</td>
                                        <td>{prov.correo_electronico || '-'}</td>
                                        <td>{prov.telefono || '-'}</td>
                                        <td>{prov.direccion || '-'}</td>
                                        <td className="text-end">
                                            <button
                                                className="btn btn-sm btn-outline-primary rounded-pill me-2 px-3"
                                                onClick={() => abrirEditar(prov)}
                                            >
                                                Editar
                                            </button>
                                            <button
                                                className="btn btn-sm btn-outline-danger rounded-pill px-3"
                                                onClick={() => handleSolicitarEliminar(prov)}
                                            >
                                                Eliminar
                                            </button>
                                        </td>
                                    </tr>
                                ))
                            )}
                        </tbody>
                    </table>
                </div>
            </div>

            {/* MODAL CREAR / EDITAR PROVEEDOR */}
            {modalForm.abierto && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0,0,0,0.5)', zIndex: 1050 }}>
                    <div className="modal-dialog modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header text-white px-4 py-3" style={{ backgroundColor: '#2b3d52' }}>
                                <h5 className="modal-title fw-semibold">
                                    {modalForm.modo === 'crear' ? 'Nuevo Proveedor' : 'Editar Proveedor'}
                                </h5>
                                <button
                                    type="button"
                                    className="btn-close btn-close-white"
                                    onClick={() => setModalForm({ abierto: false, modo: 'crear', id: null })}
                                ></button>
                            </div>
                            <form onSubmit={handleGuardarFormulario}>
                                <div className="modal-body p-4">
                                    <div className="mb-3">
                                        <label className="form-label small fw-semibold">Razón Social *</label>
                                        <input
                                            type="text"
                                            required
                                            maxLength={150}
                                            className="form-control bg-light"
                                            value={formData.razon_social}
                                            onChange={(e) => setFormData({ ...formData, razon_social: e.target.value })}
                                        />
                                    </div>
                                    <div className="mb-3">
                                        <label className="form-label small fw-semibold">RUT *</label>
                                        <input
                                            type="text"
                                            required
                                            maxLength={12}
                                            className="form-control bg-light"
                                            value={formData.rut}
                                            onChange={(e) => setFormData({ ...formData, rut: e.target.value })}
                                        />
                                    </div>
                                    <div className="mb-3">
                                        <label className="form-label small fw-semibold">Correo Electrónico</label>
                                        <input
                                            type="email"
                                            maxLength={100}
                                            className="form-control bg-light"
                                            value={formData.correo_electronico}
                                            onChange={(e) => setFormData({ ...formData, correo_electronico: e.target.value })}
                                        />
                                    </div>
                                    <div className="row g-2">
                                        <div className="col-md-5">
                                            <label className="form-label small fw-semibold">Teléfono</label>
                                            <input
                                                type="text"
                                                maxLength={9}
                                                className="form-control bg-light"
                                                value={formData.telefono}
                                                onChange={(e) => setFormData({ ...formData, telefono: e.target.value })}
                                            />
                                        </div>
                                        <div className="col-md-7">
                                            <label className="form-label small fw-semibold">Dirección</label>
                                            <input
                                                type="text"
                                                maxLength={200}
                                                className="form-control bg-light"
                                                value={formData.direccion}
                                                onChange={(e) => setFormData({ ...formData, direccion: e.target.value })}
                                            />
                                        </div>
                                    </div>
                                </div>
                                <div className="modal-footer bg-light px-4 py-3">
                                    <button
                                        type="button"
                                        className="btn btn-outline-secondary rounded-pill px-4"
                                        onClick={() => setModalForm({ abierto: false, modo: 'crear', id: null })}
                                    >
                                        Cancelar
                                    </button>
                                    <button
                                        type="submit"
                                        className="btn text-white rounded-pill px-4 fw-semibold"
                                        style={{ backgroundColor: '#2b3d52' }}
                                    >
                                        {modalForm.modo === 'crear' ? 'Guardar Proveedor' : 'Continuar a Justificación'}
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