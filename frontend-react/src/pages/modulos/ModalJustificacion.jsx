import React, { useState, useEffect } from 'react';

export default function ModalJustificacion({ solicitud, onCerrar }) {
    const [motivo, setMotivo] = useState('');
    const [enviando, setEnviando] = useState(false);
    const [error, setError] = useState('');

    useEffect(() => {
        setMotivo('');
        setError('');
        setEnviando(false);
    }, [solicitud]);

    if (!solicitud) return null;

    const esEliminacion = solicitud.tipo === 'eliminacion';

    const handleSubmit = async (e) => {
        e.preventDefault();
        const limpio = motivo.trim();
        if (limpio.length < 5) {
            setError('Debes ingresar una justificación obligatoria de al menos 5 caracteres.');
            return;
        }
        setError('');
        setEnviando(true);
        try {
            await solicitud.onConfirmar(limpio);
            onCerrar();
        } catch (err) {
            setError(err?.message || 'Ocurrió un error al enviar la solicitud.');
        } finally {
            setEnviando(false);
        }
    };

    return (
        <div
            className="modal d-block"
            tabIndex="-1"
            style={{ backgroundColor: 'rgba(0, 0, 0, 0.55)', zIndex: 1060 }}
        >
            <div className="modal-dialog modal-dialog-centered">
                <div className="modal-content border-0 shadow-lg" style={{ borderRadius: '20px', overflow: 'hidden' }}>
                    <div
                        className="modal-header px-4 py-3 text-white"
                        style={{ backgroundColor: esEliminacion ? '#dc3545' : '#2b3d52' }}
                    >
                        <h5 className="modal-title fw-semibold">
                            <i className="bi bi-shield-exclamation me-2"></i>
                            Justificar {esEliminacion ? 'Eliminación' : 'Modificación'} de {solicitud.entidadLabel}
                        </h5>
                        <button
                            type="button"
                            className="btn-close btn-close-white"
                            disabled={enviando}
                            onClick={onCerrar}
                        ></button>
                    </div>
                    <form onSubmit={handleSubmit}>
                        <div className="modal-body p-4">
                            {error && (
                                <div className="alert alert-danger py-2 small mb-3" role="alert">
                                    {error}
                                </div>
                            )}
                            <p className="small mb-2">
                                <strong>Registro afectado:</strong> {solicitud.nombreItem}
                            </p>
                            <p className="small text-muted mb-3">
                                Si tu perfil no es Administrador, este cambio <strong>no se aplicará de inmediato</strong>; pasará a la bandeja de Autorizaciones para ser aprobado o rechazado.
                            </p>
                            <label className="form-label fw-semibold text-muted small">
                                Justificación obligatoria ({motivo.length}/500) <span className="text-danger">*</span>
                            </label>
                            <textarea
                                maxLength={500}
                                required
                                disabled={enviando}
                                rows="4"
                                value={motivo}
                                onChange={(e) => {
                                    setMotivo(e.target.value);
                                    if (error) setError('');
                                }}
                                className="form-control bg-light"
                                placeholder={`Explique detalladamente el motivo de esta ${esEliminacion ? 'eliminación' : 'modificación'}...`}
                            ></textarea>
                        </div>
                        <div className="modal-footer px-4 py-3 bg-light">
                            <button
                                type="button"
                                disabled={enviando}
                                className="btn btn-outline-secondary rounded-pill px-4"
                                onClick={onCerrar}
                            >
                                Cancelar
                            </button>
                            <button
                                type="submit"
                                disabled={enviando}
                                className={`btn text-white rounded-pill px-4 fw-semibold ${esEliminacion ? 'btn-danger' : ''}`}
                                style={esEliminacion ? {} : { backgroundColor: '#2b3d52' }}
                            >
                                {enviando ? 'Enviando...' : 'Confirmar y Enviar'}
                            </button>
                        </div>
                    </form>
                </div>
            </div>
        </div>
    );
}