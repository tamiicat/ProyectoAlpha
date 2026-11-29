import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';
import { ModalJustificacionObraStyle } from "../../components/ModalJustificacionObraStyle";

export default function GestionClientes() {
    const navigate = useNavigate();

    const [clientes, setClientes] = useState([]);
    const [cargando, setCargando] = useState(true);
    const [errorCarga, setErrorCarga] = useState('');
    const [aviso, setAviso] = useState(null);
    const [avisoModal, setAvisoModal] = useState(null);
    const [busqueda, setBusqueda] = useState('');
    const [mostrarModal, setMostrarModal] = useState(false);
    const [modoEdicion, setModoEdicion] = useState(false);
    const [guardando, setGuardando] = useState(false);
    const [modalAut, setModalAut] = useState({ abierto: false, accion: 'MODIFICACION', idRegistro: null, etiqueta: '', payload: null });
    const [enviandoAut, setEnviandoAut] = useState(false);

    const estadoInicial = {
        id_cliente: null,
        nombre: '',
        rut: '',
        correo_electronico: '',
        telefono: '',
        direccion: '',
        activo: true
    };

    const [formData, setFormData] = useState(estadoInicial);

    const cargarClientes = async () => {
        setCargando(true);
        setErrorCarga('');
        try {
            const data = await apiFetch('/clientes/');
            const lista = Array.isArray(data) ? data : (data.clientes || []);
            setClientes(
                lista.map((cli, idx) => ({
                    id_cliente: cli.id_cliente ?? cli.id ?? idx + 1,
                    nombre: cli.nombre ?? '',
                    rut: cli.rut ?? '',
                    correo_electronico: cli.correo_electronico ?? cli.email ?? '',
                    telefono: cli.telefono ?? '',
                    direccion: cli.direccion ?? '',
                    activo: cli.activo !== undefined ? Boolean(cli.activo) : true
                }))
            );
        } catch (err) {
            setClientes([]);
            setErrorCarga(err?.message || 'No se pudieron cargar los clientes desde el servidor.');
        } finally {
            setCargando(false);
        }
    };

    useEffect(() => {
        cargarClientes();
    }, []);

    const clientesFiltrados = clientes.filter((cli) => {
        const termino = busqueda.toLowerCase();
        return (
            cli.nombre.toLowerCase().includes(termino) ||
            cli.rut.toLowerCase().includes(termino) ||
            cli.correo_electronico.toLowerCase().includes(termino) ||
            cli.direccion.toLowerCase().includes(termino)
        );
    });

    const handleAbrirNuevo = () => {
        setAviso(null);
        setAvisoModal(null);
        setModoEdicion(false);
        setFormData(estadoInicial);
        setMostrarModal(true);
    };

    const handleAbrirEditar = (cliente) => {
        setAviso(null);
        setAvisoModal(null);
        setModoEdicion(true);
        setFormData({ ...cliente });
        setMostrarModal(true);
    };

    const handleChange = (e) => {
        const { name, value, type, checked } = e.target;
        setFormData((prev) => ({
            ...prev,
            [name]: type === 'checkbox' ? checked : value
        }));
        if (avisoModal) setAvisoModal(null);
    };

    const handleGuardar = async (e) => {
        e.preventDefault();
        setAvisoModal(null);

        const payload = {
            nombre: formData.nombre.trim(),
            rut: formData.rut.trim(),
            correo_electronico: formData.correo_electronico.trim(),
            telefono: formData.telefono.trim(),
            direccion: formData.direccion.trim(),
            activo: formData.activo
        };

        if (modoEdicion) {
            setMostrarModal(false);
            setModalAut({
                abierto: true,
                accion: 'MODIFICACION',
                idRegistro: formData.id_cliente,
                etiqueta: `#${formData.id_cliente} - ${payload.nombre}`,
                payload
            });
            return;
        }

        setGuardando(true);
        try {
            await apiFetch('/clientes/', {
                method: 'POST',
                body: JSON.stringify(payload)
            });
            await cargarClientes();
            setMostrarModal(false);
            setAviso({
                tipo: 'success',
                mensaje: 'Cliente registrado correctamente.'
            });
        } catch (err) {
            setAvisoModal({
                tipo: 'danger',
                mensaje: `No se pudo guardar el cliente: ${err?.message || 'Error en el servidor.'}`
            });
        } finally {
            setGuardando(false);
        }
    };

    const handleDesactivar = (cliente) => {
        setAviso(null);
        setModalAut({
            abierto: true,
            accion: 'ELIMINACION',
            idRegistro: cliente.id_cliente,
            etiqueta: `#${cliente.id_cliente} - ${cliente.nombre}`,
            payload: { activo: false }
        });
    };

    const confirmarSolicitud = async (justificacion) => {
        setEnviandoAut(true);
        const esEliminar = modalAut.accion === 'ELIMINACION';
        try {
            const resp = await apiFetch(`/clientes/${modalAut.idRegistro}/`, {
                method: esEliminar ? 'DELETE' : 'PUT',
                body: JSON.stringify(esEliminar ? { justificacion } : { ...modalAut.payload, justificacion })
            });
            await cargarClientes();
            setAviso({
                tipo: resp?.requiere_autorizacion ? 'warning' : 'success',
                mensaje: resp?.mensaje || (esEliminar ? 'Cliente desactivado correctamente.' : 'Cliente actualizado correctamente.')
            });
        } catch (err) {
            setAviso({
                tipo: 'danger',
                mensaje: err?.message || 'Error al procesar la solicitud.'
            });
        } finally {
            setEnviandoAut(false);
            setModalAut({ abierto: false, accion: 'MODIFICACION', idRegistro: null, etiqueta: '', payload: null });
        }
    };

    return (
        <div className="container-xl mt-5 mb-5">
            <div className="shadow-lg" style={{ borderRadius: '25px', overflow: 'hidden' }}>
                <div className="d-flex flex-column flex-md-row justify-content-between align-items-center p-4 px-5" style={{ backgroundColor: '#2b3d52', color: 'white' }}>
                    <div className="d-flex align-items-center mb-3 mb-md-0">
                        <img src="/img/logo-fyag.png" alt="Logo FYAG" style={{ height: '60px', objectFit: 'contain' }} />
                        <div className="ms-4">
                            <h3 className="mb-0 fw-semibold">Gestión de Clientes</h3>
                            <span className="small opacity-75">Directorio de clientes para obras y despachos</span>
                        </div>
                    </div>
                    <div className="d-flex gap-2">
                        <button
                            type="button"
                            onClick={handleAbrirNuevo}
                            className="btn btn-light rounded-pill px-4 fw-semibold d-flex align-items-center gap-2"
                            style={{ color: '#2b3d52' }}
                        >
                            <i className="bi bi-plus-circle"></i> Nuevo Cliente
                        </button>
                        <button type="button" onClick={() => navigate(-1)} className="btn btn-outline-light rounded-pill px-4 fw-semibold">
                            Volver al menú
                        </button>
                    </div>
                </div>

                <div className="bg-white p-4 p-md-5 border-top-0">
                    {errorCarga && (
                        <div className="alert alert-danger d-flex justify-content-between align-items-center mb-4" role="alert">
                            <span>{errorCarga}</span>
                            <button type="button" onClick={cargarClientes} className="btn btn-sm btn-outline-danger ms-3">
                                Reintentar
                            </button>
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

                    {/* Buscador */}
                    <div className="row mb-4">
                        <div className="col-12 col-md-6">
                            <input
                                type="text"
                                value={busqueda}
                                onChange={(e) => {
                                    setBusqueda(e.target.value);
                                    if (aviso) setAviso(null);
                                }}
                                className="form-control bg-light border-light shadow-sm"
                                placeholder="Buscar por nombre/razón social, RUT, correo o dirección..."
                            />
                        </div>
                    </div>

                    <div className="table-responsive shadow-sm rounded border">
                        <table className="table table-hover align-middle mb-0">
                            <thead style={{ backgroundColor: '#f4f6f8', color: '#2b3d52' }}>
                                <tr>
                                    <th className="py-3 px-4">ID</th>
                                    <th className="py-3">Nombre / Razón Social</th>
                                    <th className="py-3">RUT</th>
                                    <th className="py-3">Correo Electrónico</th>
                                    <th className="py-3">Teléfono</th>
                                    <th className="py-3">Dirección</th>
                                    <th className="py-3 text-center">Estado</th>
                                    <th className="py-3 text-center px-4">Acciones</th>
                                </tr>
                            </thead>
                            <tbody>
                                {cargando ? (
                                    <tr>
                                        <td colSpan="8" className="text-center py-4 text-muted">
                                            Cargando clientes desde el servidor...
                                        </td>
                                    </tr>
                                ) : clientesFiltrados.length === 0 ? (
                                    <tr>
                                        <td colSpan="8" className="text-center py-4 text-muted">
                                            {errorCarga
                                                ? 'No hay datos disponibles por un error de conexión o autenticación.'
                                                : 'No se encontraron clientes registrados.'}
                                        </td>
                                    </tr>
                                ) : (
                                    clientesFiltrados.map((cli) => (
                                        <tr key={cli.id_cliente} className={!cli.activo ? 'opacity-50' : ''}>
                                            <td className="px-4 fw-semibold text-muted">{cli.id_cliente}</td>
                                            <td className="fw-semibold">{cli.nombre}</td>
                                            <td className="small text-muted">{cli.rut}</td>
                                            <td className="small">{cli.correo_electronico}</td>
                                            <td className="small">{cli.telefono}</td>
                                            <td className="small text-muted">{cli.direccion}</td>
                                            <td className="text-center">
                                                {cli.activo ? (
                                                    <span className="badge bg-success bg-opacity-10 text-success border border-success">
                                                        Activo
                                                    </span>
                                                ) : (
                                                    <span className="badge bg-secondary bg-opacity-10 text-secondary border border-secondary">
                                                        Inactivo
                                                    </span>
                                                )}
                                            </td>
                                            <td className="text-center px-4">
                                                <div className="d-flex justify-content-center gap-2">
                                                    <button
                                                        type="button"
                                                        onClick={() => handleAbrirEditar(cli)}
                                                        className="btn btn-sm btn-outline-primary"
                                                        title="Editar cliente"
                                                    >
                                                        <i className="bi bi-pencil-square"></i>
                                                    </button>
                                                    <button
                                                        type="button"
                                                        onClick={() => handleDesactivar(cli)}
                                                        disabled={!cli.activo}
                                                        className="btn btn-sm btn-outline-danger"
                                                        title="Desactivar cliente"
                                                    >
                                                        <i className="bi bi-trash"></i>
                                                    </button>
                                                </div>
                                            </td>
                                        </tr>
                                    ))
                                )}
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>

            {/* Modal para Crear / Editar Cliente */}
            {mostrarModal && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0, 0, 0, 0.5)' }}>
                    <div className="modal-dialog modal-lg modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header px-4 py-3" style={{ backgroundColor: '#2b3d52', color: 'white' }}>
                                <h5 className="modal-title fw-semibold">
                                    {modoEdicion ? `Editar Cliente #${formData.id_cliente}` : 'Registrar Nuevo Cliente'}
                                </h5>
                                <button
                                    type="button"
                                    className="btn-close btn-close-white"
                                    onClick={() => setMostrarModal(false)}
                                ></button>
                            </div>
                            <form onSubmit={handleGuardar}>
                                <div className="modal-body p-4">
                                    {avisoModal && (
                                        <div
                                            className={`alert alert-${avisoModal.tipo} alert-dismissible fade show rounded-3 mb-3 d-flex justify-content-between align-items-center`}
                                            role="alert"
                                        >
                                            <span className="small">{avisoModal.mensaje}</span>
                                            <button
                                                type="button"
                                                className="btn-close"
                                                aria-label="Cerrar"
                                                onClick={() => setAvisoModal(null)}
                                            ></button>
                                        </div>
                                    )}

                                    <div className="row g-3">
                                        <div className="col-12 col-md-7">
                                            <label className="form-label fw-semibold text-muted small">Nombre o Razón Social</label>
                                            <input
                                                type="text"
                                                name="nombre"
                                                maxLength={150}
                                                required
                                                value={formData.nombre}
                                                onChange={handleChange}
                                                className="form-control bg-light"
                                                placeholder="Ej: Agroindustrial Ñuble Ltda."
                                            />
                                        </div>
                                        <div className="col-12 col-md-5">
                                            <label className="form-label fw-semibold text-muted small">RUT</label>
                                            <input
                                                type="text"
                                                name="rut"
                                                maxLength={12}
                                                required
                                                value={formData.rut}
                                                onChange={handleChange}
                                                className="form-control bg-light"
                                                placeholder="Ej: 76.890.123-4"
                                            />
                                        </div>
                                        <div className="col-12 col-md-7">
                                            <label className="form-label fw-semibold text-muted small">Correo Electrónico</label>
                                            <input
                                                type="email"
                                                name="correo_electronico"
                                                maxLength={100}
                                                required
                                                value={formData.correo_electronico}
                                                onChange={handleChange}
                                                className="form-control bg-light"
                                                placeholder="contacto@cliente.cl"
                                            />
                                        </div>
                                        <div className="col-12 col-md-5">
                                            <label className="form-label fw-semibold text-muted small">Teléfono</label>
                                            <input
                                                type="tel"
                                                name="telefono"
                                                maxLength={9}
                                                required
                                                value={formData.telefono}
                                                onChange={handleChange}
                                                className="form-control bg-light"
                                                placeholder="Ej: 942112233"
                                            />
                                        </div>
                                        <div className="col-12">
                                            <label className="form-label fw-semibold text-muted small">Dirección</label>
                                            <input
                                                type="text"
                                                name="direccion"
                                                maxLength={200}
                                                required
                                                value={formData.direccion}
                                                onChange={handleChange}
                                                className="form-control bg-light"
                                                placeholder="Ej: Av. Libertad #850, Chillán"
                                            />
                                        </div>
                                        {modoEdicion && (
                                            <div className="col-12">
                                                <div className="form-check form-switch mt-2">
                                                    <input
                                                        className="form-check-input"
                                                        type="checkbox"
                                                        id="switchActivoCliente"
                                                        name="activo"
                                                        checked={formData.activo}
                                                        onChange={handleChange}
                                                    />
                                                    <label className="form-check-label small fw-semibold text-muted" htmlFor="switchActivoCliente">
                                                        Cliente activo en el sistema
                                                    </label>
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                </div>
                                <div className="modal-footer px-4 py-3 bg-light">
                                    <button
                                        type="button"
                                        disabled={guardando}
                                        className="btn btn-outline-secondary rounded-pill px-4"
                                        onClick={() => setMostrarModal(false)}
                                    >
                                        Cancelar
                                    </button>
                                    <button
                                        type="submit"
                                        disabled={guardando}
                                        className="btn text-white rounded-pill px-4 fw-semibold"
                                        style={{ backgroundColor: '#2b3d52' }}
                                    >
                                        {guardando ? 'Guardando...' : (modoEdicion ? 'Guardar Cambios' : 'Registrar Cliente')}
                                    </button>
                                </div>
                            </form>
                        </div>
                    </div>
                </div>
            )}

            <ModalJustificacionObraStyle
                abierto={modalJustificacion.abierto}
                tipoEntidad="Cliente"
                accion={modalJustificacion.accion} // "MODIFICACION" o "ELIMINACION"
                identificador={
                    modalJustificacion.item
                    ? `${modalJustificacion.item.rut || `#${modalJustificacion.item.id_cliente}`} — ${modalJustificacion.item.razon_social}`
                    : ""
                }
                cargando={enviandoSolicitud}
                onCancelar={() => setModalJustificacion({ abierto: false, accion: "MODIFICACION", item: null })}
                onConfirmar={(textoJustificacion) => ejecutarAccionConJustificacion(textoJustificacion)}
            />
        </div>
    );
}