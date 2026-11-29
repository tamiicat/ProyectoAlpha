import React, { useState, useEffect } from "react";

export default function ModalJustificacion({
    abierto,
    accion = "MODIFICACION", // "MODIFICACION" | "ELIMINACION"
    entidadLabel = "",
    cargando = false,
    onConfirmar,
    onCancelar,
    }) {
    const [justificacion, setJustificacion] = useState("");
    const [errorLocal, setErrorLocal] = useState("");

    useEffect(() => {
        if (abierto) {
        setJustificacion("");
        setErrorLocal("");
        }
    }, [abierto]);

    if (!abierto) return null;

    const esEliminar = accion === "ELIMINACION";

    const handleSubmit = (e) => {
        e.preventDefault();
        const texto = justificacion.trim();
        if (texto.length < 5) {
        setErrorLocal("Debe ingresar una justificación obligatoria (mínimo 5 caracteres).");
        return;
        }
        setErrorLocal("");
        onConfirmar(texto);
    };

    return (
        <div
        style={{
            position: "fixed",
            inset: 0,
            backgroundColor: "rgba(15, 23, 42, 0.55)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 9999,
            padding: "16px",
        }}
        >
        <div
            className="card shadow-lg border-0"
            style={{ width: "100%", maxWidth: "460px", borderRadius: "12px" }}
        >
            <div className="card-body p-4">
            <h5 className="fw-bold mb-2">
                {esEliminar ? "Justificar Eliminación" : "Justificar Modificación"}
            </h5>
            <p className="text-muted small mb-3">
                Estás solicitando la{" "}
                <strong>{esEliminar ? "eliminación" : "modificación"}</strong>
                {entidadLabel ? <> de <strong>{entidadLabel}</strong></> : null}. Esta
                solicitud quedará pendiente de aprobación por el Administrador.
            </p>

            <form onSubmit={handleSubmit}>
                <div className="mb-3">
                <label className="form-label fw-semibold small">
                    Justificación obligatoria <span className="text-danger">*</span>
                </label>
                <textarea
                    className="form-control"
                    rows={3}
                    value={justificacion}
                    onChange={(e) => setJustificacion(e.target.value)}
                    placeholder="Ingrese el motivo detallado de este cambio..."
                    required
                    autoFocus
                />
                {errorLocal && (
                    <div className="text-danger small mt-1">{errorLocal}</div>
                )}
                </div>

                <div className="d-flex justify-content-end gap-2">
                <button
                    type="button"
                    className="btn btn-outline-secondary btn-sm"
                    onClick={onCancelar}
                    disabled={cargando}
                >
                    Cancelar
                </button>
                <button
                    type="submit"
                    className={`btn btn-sm ${esEliminar ? "btn-danger" : "btn-primary"}`}
                    disabled={cargando}
                >
                    {cargando ? "Enviando..." : "Enviar Solicitud"}
                </button>
                </div>
            </form>
            </div>
        </div>
        </div>
    );
}