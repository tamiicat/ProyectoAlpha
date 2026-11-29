import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';
import { ModalJustificacionObraStyle } from "../../components/ModalJustificacionObraStyle";

export default function GestionProveedores() {
    const navigate = useNavigate();

    const [proveedores, setProveedores] = useState([]);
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
        id_proveedor: null,
        razon_social: '',
        rut: '',
        correo_electronico: '',
        telefono: '',
        direccion: '',
        activo: true
    };

    const [formData, setFormData] = useState(estadoInicial);

    const cargarProveedores = async () => {
        setCargando(true);
        setErrorCarga('');
        try {
            const data = await apiFetch('/proveedores/');
            const lista = Array.isArray(data) ? data : (data.proveedores || []);
            setProveedores(
                lista.map((prov, idx) => ({
                    id_proveedor: prov.id_proveedor ?? prov.id ?? idx + 1,
                    razon_social: prov.razon_social ?? prov.nombre ?? '',
                    rut: prov.rut ?? '',
                    correo_electronico: prov.correo_electronico ?? prov.email ?? '',
                    telefono: prov.telefono ?? '',
                    direccion: prov.direccion ?? '',
                    activo: prov.activo !== undefined ? Boolean(prov.activo) : true
                }))
            );
        } catch (err) {
            setProveedores([]);
            setErrorCarga(err?.message || 'No se pudieron cargar los proveedores desde el servidor.');
        } finally {
            setCargando(false);
        }
    };

    useEffect(() => {
        cargarProveedores();
    }, []);

    const proveedoresFiltrados = proveedores.filter((prov) => {
        const termino = busqueda.toLowerCase();
        return (
            prov.razon_social.toLowerCase().includes(termino) ||
            prov.rut.toLowerCase().includes(termino) ||
            prov.correo_electronico.toLowerCase().includes(termino) ||
            prov.direccion.toLowerCase().includes(termino)
        );
    });

    const handleAbrirNuevo = () => {
        setAviso(null);
        setAvisoModal(null);
        setModoEdicion(false);
        setFormData(estadoInicial);
        setMostrarModal(true);
    };

    const handleAbrirEditar = (proveedor) => {
        setAviso(null);
        setAvisoModal(null);
        setModoEdicion(true);
        setFormData({ ...proveedor });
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
            razon_social: formData.razon_social.trim(),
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
                idRegistro: formData.id_proveedor,
                etiqueta: `#${formData.id_proveedor} - ${payload.razon_social}`,
                payload
            });
            return;
        }

        setGuardando(true);
        try {
            await apiFetch('/proveedores/', {
                method: 'POST',
                body: JSON.stringify(payload)
            });
            await cargarProveedores();
            setMostrarModal(false);
            setAviso({
                tipo: 'success',
                mensaje: 'Proveedor registrado correctamente.'
            });
        } catch (err) {
            setAvisoModal({
                tipo: 'danger',
                mensaje: `No se pudo guardar el proveedor: ${err?.message || 'Error en el servidor.'}`
            });
        } finally {
            setGuardando(false);
        }
    };

    const handleDesactivar = (proveedor) => {
        setAviso(null);
        setModalAut({
            abierto: true,
            accion: 'ELIMINACION',
            idRegistro: proveedor.id_proveedor,
            etiqueta: `#${proveedor.id_proveedor} - ${proveedor.razon_social}`,
            payload: { activo: false }
        });
    };

    const confirmarSolicitud = async (justificacion) => {
        setEnviandoAut(true);
        const esEliminar = modalAut.accion === 'ELIMINACION';
        try {
            const resp = await apiFetch(`/proveedores/${modalAut.idRegistro}/`, {
                method: esEliminar ? 'DELETE' : 'PUT',
                body: JSON.stringify(esEliminar ? { justificacion } : { ...modalAut.payload, justificacion })
            });
            await cargarProveedores();
            setAviso({
                tipo: resp?.requiere_autorizacion ? 'warning' : 'success',
                mensaje: resp?.mensaje || (esEliminar ? 'Proveedor desactivado correctamente.' : 'Proveedor actualizado correctamente.')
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
                            <h3 className="mb-0 fw-semibold">Gestión de Proveedores</h3>
                            <span className="small opacity-75">Directorio y administración de proveedores registrados</span>
                        </div>
                    </div>
                    <div className="d-flex gap-2">
                        <button
                            type="button"
                            onClick={handleAbrirNuevo}
                            className="btn btn-light rounded-pill px-4 fw-semibold d-flex align-items-center gap-2"
                            style={{ color: '#2b3d52' }}
                        >
                            <i className="bi bi-plus-circle"></i> Nuevo Proveedor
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
                            <button type="button" onClick={cargarProveedores} className="btn btn-sm btn-outline-danger ms-3">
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
                                placeholder="Buscar por razón social, RUT, correo o dirección..."
                            />
                        </div>
                    </div>

                    <div className="table-responsive shadow-sm rounded border">
                        <table className="table table-hover align-middle mb-0">
                            <thead style={{ backgroundColor: '#f4f6f8', color: '#2b3d52' }}>
                                <tr>
                                    <th className="py-3 px-4">ID</th>
                                    <th className="py-3">Razón Social</th>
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
                                            Cargando proveedores desde el servidor...
                                        </td>
                                    </tr>
                                ) : proveedoresFiltrados.length === 0 ? (
                                    <tr>
                                        <td colSpan="8" className="text-center py-4 text-muted">
                                            {errorCarga
                                                ? 'No hay datos disponibles por un error de conexión o autenticación.'
                                                : 'No se encontraron proveedores registrados.'}
                                        </td>
                                    </tr>
                                ) : (
                                    proveedoresFiltrados.map((prov) => (
                                        <tr key={prov.id_proveedor} className={!prov.activo ? 'opacity-50' : ''}>
                                            <td className="px-4 fw-semibold text-muted">{prov.id_proveedor}</td>
                                            <td className="fw-semibold">{prov.razon_social}</td>
                                            <td className="small text-muted">{prov.rut}</td>
                                            <td className="small">{prov.correo_electronico}</td>
                                            <td className="small">{prov.telefono}</td>
                                            <td className="small text-muted">{prov.direccion}</td>
                                            <td className="text-center">
                                                {prov.activo ? (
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
                                                        onClick={() => handleAbrirEditar(prov)}
                                                        className="btn btn-sm btn-outline-primary"
                                                        title="Editar proveedor"
                                                    >
                                                        <i className="bi bi-pencil-square"></i>
                                                    </button>
                                                    <button
                                                        type="button"
                                                        onClick={() => handleDesactivar(prov)}
                                                        disabled={!prov.activo}
                                                        className="btn btn-sm btn-outline-danger"
                                                        title="Desactivar proveedor"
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

            {/* Modal para Crear / Editar Proveedor */}
            {mostrarModal && (
                <div className="modal d-block" tabIndex="-1" style={{ backgroundColor: 'rgba(0, 0, 0, 0.5)' }}>
                    <div className="modal-dialog modal-lg modal-dialog-centered">
                        <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                            <div className="modal-header px-4 py-3" style={{ backgroundColor: '#2b3d52', color: 'white' }}>
                                <h5 className="modal-title fw-semibold">
                                    {modoEdicion ? `Editar Proveedor #${formData.id_proveedor}` : 'Registrar Nuevo Proveedor'}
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
                                            <label className="form-label fw-semibold text-muted small">Razón Social</label>
                                            <input
                                                type="text"
                                                name="razon_social"
                                                maxLength={150}
                                                required
                                                value={formData.razon_social}
                                                onChange={handleChange}
                                                className="form-control bg-light"
                                                placeholder="Ej: Empresa Ñuble SpA"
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
                                                placeholder="Ej: 76.123.456-K"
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
                                                placeholder="contacto@proveedor.cl"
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
                                                placeholder="Ej: 912345678"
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
                                                placeholder="Ej: Av. O'Higgins #450, Chillán"
                                            />
                                        </div>
                                        {modoEdicion && (
                                            <div className="col-12">
                                                <div className="form-check form-switch mt-2">
                                                    <input
                                                        className="form-check-input"
                                                        type="checkbox"
                                                        id="switchActivoProveedor"
                                                        name="activo"
                                                        checked={formData.activo}
                                                        onChange={handleChange}
                                                    />
                                                    <label className="form-check-label small fw-semibold text-muted" htmlFor="switchActivoProveedor">
                                                        Proveedor activo en el sistema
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
                                        {guardando ? 'Guardando...' : (modoEdicion ? 'Guardar Cambios' : 'Registrar Proveedor')}
                                    </button>
                                </div>
                            </form>
                        </div>
                    </div>
                </div>
            )}

            <ModalJustificacionObraStyle
                abierto={modalJustificacion.abierto}
                tipoEntidad="Proveedor"
                accion={modalJustificacion.accion} // "MODIFICACION" o "ELIMINACION"
                identificador={
                    modalJustificacion.item
                    ? `${modalJustificacion.item.rut || `#${modalJustificacion.item.id_proveedor}`} — ${modalJustificacion.item.razon_social}`
                    : ""
                }
                cargando={enviandoSolicitud}
                onCancelar={() => setModalJustificacion({ abierto: false, accion: "MODIFICACION", item: null })}
                onConfirmar={(textoJustificacion) => ejecutarAccionConJustificacion(textoJustificacion)}
            />
        </div>
    );
}