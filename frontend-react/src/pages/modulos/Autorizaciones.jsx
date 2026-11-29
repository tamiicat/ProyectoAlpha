import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../services/api';

export default function Autorizaciones() {
    const navigate = useNavigate();
    const [solicitudes, setSolicitudes] = useState([]);
    const [filtroEstado, setFiltroEstado] = useState('PENDIENTE');
    const [cargando, setCargando] = useState(true);
    const [procesandoId, setProcesandoId] = useState(null);
    const [aviso, setAviso] = useState(null);

    const cargarAutorizaciones = useCallback(async () => {
        setCargando(true);
        try {
            const query = filtroEstado !== 'TODOS' ? `?estado=${filtroEstado}` : '';
            const res = await apiFetch(`/autorizaciones/${query}`);
            setSolicitudes(Array.isArray(res?.autorizaciones) ? res.autorizaciones : []);
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'Error al cargar autorizaciones.' });
        } finally {
            setCargando(false);
        }
    }, [filtroEstado]);

    useEffect(() => {
        cargarAutorizaciones();
    }, [cargarAutorizaciones]);

    const handleResolver = async (idAutorizacion, estado) => {
        setProcesandoId(idAutorizacion);
        try {
            const res = await apiFetch('/autorizaciones/', {
                method: 'POST',
                body: JSON.stringify({
                    id_autorizacion: idAutorizacion,
                    estado, // 'APROBADA' o 'RECHAZADA'
                }),
            });
            setAviso({
                tipo: estado === 'APROBADA' ? 'success' : 'secondary',
                mensaje: res?.mensaje || `Solicitud ${estado.toLowerCase()} correctamente.`,
            });
            await cargarAutorizaciones();
        } catch (err) {
            setAviso({ tipo: 'danger', mensaje: err?.message || 'No se pudo procesar la autorización.' });
        } finally {
            setProcesandoId(null);
        }
    };

    return (
        <div className="container py-4">
            <div className="d-flex flex-wrap justify-content-between align-items-center mb-4 gap-2">
                <div>
                    <h2 className="fw-bold text-dark mb-1">Autorizaciones del Administrador</h2>
                    <p className="text-muted small mb-0">
                        Revise la justificación y apruebe o rechace las solicitudes de modificación o eliminación.
                    </p>
                </div>
                <div className="d-flex gap-2">
                    <select
                        className="form-select rounded-pill"
                        value={filtroEstado}
                        onChange={(e) => setFiltroEstado(e.target.value)}
                    >
                        <option value="PENDIENTE">Pendientes</option>
                        <option value="APROBADA">Aprobadas</option>
                        <option value="RECHAZADA">Rechazadas</option>
                        <option value="TODOS">Todas</option>
                    </select>
                    <button className="btn btn-outline-secondary rounded-pill px-4" onClick={() => navigate(-1)}>
                        Volver
                    </button>
                </div>
            </div>

            {aviso && (
                <div className={`alert alert-${aviso.tipo} alert-dismissible fade show`} role="alert">
                    {aviso.mensaje}
                    <button type="button" className="btn-close" onClick={() => setAviso(null)}></button>
                </div>
            )}

            <div className="card border-0 shadow-sm" style={{ borderRadius: '18px', overflow: 'hidden' }}>
                <div className="table-responsive">
                    <table className="table table-hover align-middle mb-0">
                        <thead className="table-light">
                            <tr>
                                <th>ID</th>
                                <th>Fecha</th>
                                <th>Solicitante</th>
                                <th>Tabla / Módulo</th>
                                <th>Acción</th>
                                <th>Motivo y Justificación</th>
                                <th>Estado</th>
                                <th className="text-end">Resolución</th>
                            </tr>
                        </thead>
                        <tbody>
                            {cargando ? (
                                <tr>
                                    <td colSpan="8" className="text-center py-4 text-muted">Cargando solicitudes...</td>
                                </tr>
                            ) : solicitudes.length === 0 ? (
                                <tr>
                                    <td colSpan="8" className="text-center py-4 text-muted">No hay solicitudes en este estado.</td>
                                </tr>
                            ) : (
                                solicitudes.map((sol) => {
                                    const idAut = sol.id_autorizacion || sol.id;
                                    const esPendiente = (sol.estado || '').toUpperCase() === 'PENDIENTE';
                                    const esEliminacion = (sol.accion || '').toUpperCase().includes('ELIM');

                                    return (
                                        <tr key={idAut}>
                                            <td className="fw-semibold">#{idAut}</td>
                                            <td className="small">{sol.fecha_solicitud || sol.fecha}</td>
                                            <td>{sol.solicitante}</td>
                                            <td>
                                                <span className="badge bg-light text-dark border text-uppercase">
                                                    {sol.tabla_afectada || sol.modulo}
                                                </span>
                                            </td>
                                            <td>
                                                <span className={`badge ${esEliminacion ? 'bg-danger' : 'bg-warning text-dark'}`}>
                                                    {sol.accion}
                                                </span>
                                            </td>
                                            <td style={{ maxWidth: '320px' }}>
                                                <div className="fw-semibold small">{sol.motivo}</div>
                                                <div className="text-muted small">{sol.justificacion}</div>
                                            </td>
                                            <td>
                                                <span
                                                    className={`badge ${
                                                        esPendiente
                                                            ? 'bg-secondary'
                                                            : sol.estado === 'APROBADA'
                                                            ? 'bg-success'
                                                            : 'bg-danger'
                                                    }`}
                                                >
                                                    {sol.estado}
                                                </span>
                                            </td>
                                            <td className="text-end">
                                                {esPendiente ? (
                                                    <div className="d-inline-flex gap-2">
                                                        <button
                                                            disabled={procesandoId === idAut}
                                                            className="btn btn-sm btn-success rounded-pill px-3"
                                                            onClick={() => handleResolver(idAut, 'APROBADA')}
                                                        >
                                                            Aceptar
                                                        </button>
                                                        <button
                                                            disabled={procesandoId === idAut}
                                                            className="btn btn-sm btn-outline-danger rounded-pill px-3"
                                                            onClick={() => handleResolver(idAut, 'RECHAZADA')}
                                                        >
                                                            Rechazar
                                                        </button>
                                                    </div>
                                                ) : (
                                                    <span className="text-muted small">
                                                        {sol.ejecutada ? 'Ejecutada en BD' : 'Resuelta'}
                                                    </span>
                                                )}
                                            </td>
                                        </tr>
                                    );
                                })
                            )}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    );
}