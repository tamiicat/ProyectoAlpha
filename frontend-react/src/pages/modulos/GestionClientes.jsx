import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';
import ModalJustificacion from './ModalJustificacion';

export default function GestionClientes() {
    const navigate = useNavigate();
    const [clientes, setClientes] = useState([]);
    const [busqueda, setBusqueda] = useState('');
    const [cargando, setCargando] = useState(true);
    const [aviso, setAviso] = useState(null);

    const [modalForm, setModalForm] = useState({ abierto: false, modo: 'crear', id: null });
    const [formData, setFormData] = useState({
        nombres: '',
        apellidos: '',
        rut: '',
        correo_electronico: '',
        telefono: '',
        direccion: '',
    });
    const [solicitudJustificacion, setSolicitudJustificacion] = useState(null);

    const cargarClientes = useCallback(async () => {
        setCargando(true);
        try {
            const res = await apiFetch('/clientes/');
            const lista = Array.isArray(res?.clientes) ? res.clientes : [];
            setClientes(lista.filter((c) => c.activo !== false));
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al cargar clientes.' });
        } finally {
            setCargando(false);
        }
    }, []);

    useEffect(() => {
        cargarClientes();
    }, [cargarClientes]);

    const abrirCrear = () => {
        setFormData({ nombres: '', apellidos: '', rut: '', correo_electronico: '', telefono: '', direccion: '' });
        setModalForm({ abierto: true, modo: 'crear', id: null });
    };

    const abrirEditar = (cli) => {
        setFormData({
            nombres: cli.nombres || '',
            apellidos: cli.apellidos || '',
            rut: cli.rut || '',
            correo_electronico: cli.correo_electronico || cli.correo || '',
            telefono: cli.telefono || '',
            direccion: cli.direccion || '',
        });
        setModalForm({ abierto: true, modo: 'editar', id: cli.id_cliente || cli.id });
    };

    // CREAR (directo) vs EDITAR (envuelto en ModalJustificacion)
    const handleGuardarFormulario = async (e) => {
        e.preventDefault();
        if (modalForm.modo === 'crear') {
            try {
                await apiFetch('/clientes/', {
                    method: 'POST',
                    body: JSON.stringify(formData),
                });
                setModalForm({ abierto: false, modo: 'crear', id: null });
                setAviso({ tipo: 'success', mensaje: 'Cliente registrado correctamente.' });
                await cargarClientes();
            } catch (err) {
                setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al crear cliente.' });
            }
            return;
        }

        const idTarget = modalForm.id;
        const datosSnap = { ...formData };
        setModalForm({ abierto: false, modo: 'crear', id: null });

        setSolicitudJustificacion({
            tipo: 'modificacion',
            entidadLabel: 'Cliente',
            nombreItem: `${datosSnap.nombres} ${datosSnap.apellidos} (${datosSnap.rut})`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/clientes/${idTarget}/`, {
                    method: 'PUT',
                    body: JSON.stringify({ ...datosSnap, justificacion }),
                });
                await cargarClientes();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Cliente actualizado correctamente.',
                });
            },
        });
    };

    // ELIMINAR (envuelto en ModalJustificacion)
    const handleSolicitarEliminar = (cli) => {
        const idTarget = cli.id_cliente || cli.id;
        setSolicitudJustificacion({
            tipo: 'eliminacion',
            entidadLabel: 'Cliente',
            nombreItem: `${cli.nombres} ${cli.apellidos} (${cli.rut})`,
            onConfirmar: async (justificacion) => {
                const res = await apiFetch(`/clientes/${idTarget}/`, {
                    method: 'DELETE',
                    body: JSON.stringify({ justificacion }),
                });
                await cargarClientes();
                setAviso({
                    tipo: res?.requiere_autorizacion ? 'warning' : 'success',
                    mensaje: res?.mensaje || 'Cliente eliminado correctamente.',
                });
            },
        });
    };

    const filtrados = clientes.filter((c) => {
        const q = busqueda.toLowerCase();
        return (
            !q ||
            `${c.nombres} ${c.apellidos}`.toLowerCase().includes(q) ||
            (c.rut || '').toLowerCase().includes(q) ||
            (c.correo_electronico || '').toLowerCase().includes(q)
        );
    });

    return (
        <div className="container py-4">
            <div className="d-flex flex-wrap justify-content-between align-items-center mb-4 gap-2">
                <div>
                    <h2 className="fw-bold text-dark mb-1">Gestión de Clientes</h2>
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
                        + Nuevo Cliente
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
                        placeholder="Buscar cliente por nombre, apellido, RUT o correo..."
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
                                <th>Nombre Completo</th>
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
                                    <td colSpan="7" className="text-center py-4 text-muted">Cargando clientes...</td>
                                </tr>
                            ) : filtrados.length === 0 ? (
                                <tr>
                                    <td colSpan="7" className="text-center py-4 text-muted">No hay clientes registrados.</td>
                                </tr>
                            ) : (
                                filtrados.map((cli) => (
                                    <tr key={cli.id_cliente || cli.id}>
                                        <td>#{cli.id_cliente || cli.id}</td>
                                        <td className="fw-semibold">{`${cli.nombres || ''} ${cli.apellidos || ''}`.trim()}</td>
                                        <td>{cli.rut}</td>
                                        <td>{cli.correo_electronico || '-'}</td>
                                        <td>{cli.telefono || '-'}</td>
                                        <td>{cli.direccion || '-'}</td>
                                        <td className="text-end">
                                            <button
                                                className="btn btn-sm btn-outline-primary rounded-pill me-2 px-3"
                                                onClick={() => abrirEditar(cli)}
                                            >
                                                Editar
                                            </button>
                                            <button
                                                className="btn btn-sm btn-outline-danger rounded-pill px-3"
                                                onClick={() => handleSolicitarEliminar(cli)}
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

            {/* MODAL CREAR / EDITAR CLIENTE */}
            {modalForm.abierto && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0,0,0,0.5)', zIndex: 1050 }}>
                    <div className="modal-dialog modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header text-white px-4 py-3" style={{ backgroundColor: '#2b3d52' }}>
                                <h5 className="modal-title fw-semibold">
                                    {modalForm.modo === 'crear' ? 'Nuevo Cliente' : 'Editar Cliente'}
                                </h5>
                                <button
                                    type="button"
                                    className="btn-close btn-close-white"
                                    onClick={() => setModalForm({ abierto: false, modo: 'crear', id: null })}
                                ></button>
                            </div>
                            <form onSubmit={handleGuardarFormulario}>
                                <div className="modal-body p-4">
                                    <div className="row g-2 mb-3">
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Nombres *</label>
                                            <input
                                                type="text"
                                                required
                                                maxLength={100}
                                                className="form-control bg-light"
                                                value={formData.nombres}
                                                onChange={(e) => setFormData({ ...formData, nombres: e.target.value })}
                                            />
                                        </div>
                                        <div className="col-md-6">
                                            <label className="form-label small fw-semibold">Apellidos *</label>
                                            <input
                                                type="text"
                                                required
                                                maxLength={100}
                                                className="form-control bg-light"
                                                value={formData.apellidos}
                                                onChange={(e) => setFormData({ ...formData, apellidos: e.target.value })}
                                            />
                                        </div>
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
                                        {modalForm.modo === 'crear' ? 'Guardar Cliente' : 'Continuar a Justificación'}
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