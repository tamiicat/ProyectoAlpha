import React, { useState, useEffect } from "react";

export function ModalJustificacionObraStyle(props) {
    // Compatibilidad automática con props nuevas y props del antiguo ModalJustificacion.jsx
    const estaAbierto = Boolean(
        props.abierto ?? props.isOpen ?? props.open ?? props.show ?? props.visible
    );

    const tipoEntidad = props.tipoEntidad || props.modulo || "Registro";
    const accionRaw = String(props.accion || props.action || props.tipo || "MODIFICACION").toUpperCase();
    const esEliminacion = accionRaw.includes("ELIM") || accionRaw === "DELETE";

    const identificador =
        props.identificador ||
        props.entidadNombre ||
        props.itemName ||
        props.detalle ||
        props.subtitulo ||
        "";

    const tituloPersonalizado = props.titulo || props.title;
    const tituloModal =
        tituloPersonalizado ||
        (esEliminacion
            ? `Justificar Eliminación de ${tipoEntidad}`
            : `Justificar Edición de ${tipoEntidad}`);

    const cargando = Boolean(props.cargando ?? props.loading ?? props.enviando ?? props.isSubmitting);

    const alConfirmar =
        props.onConfirmar || props.onConfirm || props.onSubmit || props.onEnviar || (() => {});
    const alCancelar =
        props.onCancelar || props.onClose || props.onCancel || props.onCerrar || (() => {});

    const [justificacion, setJustificacion] = useState("");
    const [error, setError] = useState("");

    useEffect(() => {
        if (estaAbierto) {
            setJustificacion("");
            setError("");
        }
    }, [estaAbierto]);

    if (!estaAbierto) return null;

    const placeholderTexto = esEliminacion
        ? `Indique por qué necesita eliminar este ${tipoEntidad.toLowerCase()}...`
        : `Indique por qué necesita editar este ${tipoEntidad.toLowerCase()}...`;

    const manejarSubmit = (e) => {
        e.preventDefault();
        const limpio = justificacion.trim();
        if (limpio.length < 5) {
            setError("La justificación es obligatoria (mínimo 5 caracteres).");
            return;
        }
        setError("");
        alConfirmar(limpio);
    };

    return (
        <div
            style={{
                position: "fixed",
                inset: 0,
                zIndex: 9999,
                backgroundColor: "rgba(15, 23, 42, 0.65)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                padding: "16px",
            }}
        >
            <div
                style={{
                    width: "100%",
                    maxWidth: "520px",
                    backgroundColor: "#ffffff",
                    borderRadius: "14px",
                    overflow: "hidden",
                    boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.25)",
                    fontFamily: "inherit",
                }}
            >
                {/* ENCABEZADO DINÁMICO QUE RESPETA EL COLOR DEL ROL ACTIVO */}
                <div
                    style={{
                        backgroundColor: esEliminacion ? "#dc2626" : "var(--fyag-navy, #1b2e42)",
                        color: "#ffffff",
                        padding: "16px 22px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                    }}
                >
                    <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                        <svg
                            width="20"
                            height="20"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="#ffffff"
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                        >
                            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                            <line x1="12" y1="8" x2="12" y2="12" />
                            <line x1="12" y1="16" x2="12.01" y2="16" />
                        </svg>
                        <h3 style={{ margin: 0, fontSize: "17px", fontWeight: 700, color: "#ffffff" }}>
                            {tituloModal}
                        </h3>
                    </div>

                    <button
                        type="button"
                        disabled={cargando}
                        onClick={alCancelar}
                        style={{
                            background: "transparent",
                            border: "none",
                            color: "#e2e8f0",
                            fontSize: "22px",
                            lineHeight: 1,
                            cursor: "pointer",
                            padding: "0 4px",
                        }}
                        aria-label="Cerrar"
                    >
                        &times;
                    </button>
                </div>

                {/* CUERPO BLANCO */}
                <form onSubmit={manejarSubmit} style={{ padding: "22px", backgroundColor: "#ffffff" }}>
                    {identificador && (
                        <p style={{ margin: "0 0 8px 0", fontSize: "14px", color: "#1e293b" }}>
                            <strong>{tipoEntidad}:</strong> {identificador}
                        </p>
                    )}

                    <p style={{ margin: "0 0 18px 0", fontSize: "13.5px", color: "#64748b", lineHeight: 1.45 }}>
                        Esta acción <strong>no se aplicará de inmediato</strong>. Se enviará al panel de
                        Autorizaciones para que un superior la apruebe o rechace.
                    </p>

                    <div style={{ marginBottom: "20px" }}>
                        <label
                            style={{
                                display: "block",
                                fontSize: "13.5px",
                                fontWeight: 600,
                                color: "#334155",
                                marginBottom: "8px",
                            }}
                        >
                            Motivo / Justificación obligatoria ({justificacion.length}/500)
                        </label>

                        <textarea
                            rows={4}
                            maxLength={500}
                            value={justificacion}
                            onChange={(e) => {
                                setJustificacion(e.target.value);
                                if (error) setError("");
                            }}
                            placeholder={placeholderTexto}
                            style={{
                                width: "100%",
                                boxSizing: "border-box",
                                borderRadius: "8px",
                                border: error ? "1.5px solid #dc2626" : "1px solid #cbd5e1",
                                padding: "12px",
                                fontSize: "14px",
                                color: "#0f172a",
                                backgroundColor: "#ffffff",
                                outline: "none",
                                resize: "vertical",
                            }}
                            required
                        />

                        {error && (
                            <p style={{ margin: "6px 0 0 0", fontSize: "12.5px", color: "#dc2626", fontWeight: 500 }}>
                                {error}
                            </p>
                        )}
                    </div>

                    <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                        <button
                            type="button"
                            disabled={cargando}
                            onClick={alCancelar}
                            style={{
                                padding: "10px 20px",
                                borderRadius: "9999px",
                                border: "1px solid #cbd5e1",
                                backgroundColor: "#ffffff",
                                color: "#334155",
                                fontSize: "14px",
                                fontWeight: 600,
                                cursor: "pointer",
                            }}
                        >
                            Cancelar
                        </button>

                        <button
                            type="submit"
                            disabled={cargando}
                            style={{
                                padding: "10px 22px",
                                borderRadius: "9999px",
                                border: "none",
                                backgroundColor: esEliminacion ? "#b91c1c" : "var(--fyag-navy, #1b2e42)",
                                color: "#ffffff",
                                fontSize: "14px",
                                fontWeight: 600,
                                cursor: cargando ? "not-allowed" : "pointer",
                                opacity: cargando ? 0.75 : 1,
                            }}
                        >
                            {cargando ? "Enviando..." : "Enviar para Aprobación"}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
}

export default ModalJustificacionObraStyle;