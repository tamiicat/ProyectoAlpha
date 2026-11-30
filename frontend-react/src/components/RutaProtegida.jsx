import React from 'react';
import { Navigate } from 'react-router-dom';

const RUTAS_INICIO = {
  admin: '/admin',
  bodeguero: '/bodeguero',
  tecnico: '/tecnico',
  finanzas: '/finanzas',
  supervisor: '/supervisor',
};

const normalizarRol = (rolCrudo) => {
  const txt = String(rolCrudo || '').toLowerCase().trim();
  if (txt.includes('admin')) return 'admin';
  if (txt.includes('bodeg')) return 'bodeguero';
  if (txt.includes('tecnic') || txt.includes('técnic')) return 'tecnico';
  if (txt.includes('finanz')) return 'finanzas';
  if (txt.includes('supervis')) return 'supervisor';
  return '';
};

export default function RutaProtegida({ rolesPermitidos = [], children }) {
  let sesion = null;
  try {
    sesion = JSON.parse(
      localStorage.getItem('usuarioFYAG') || sessionStorage.getItem('usuarioFYAG') || 'null'
    );
  } catch {
    sesion = null;
  }

  const token = sesion?.token || sesion?.access_token;
  const rolUsuario = normalizarRol(sesion?.rol || sesion?.role);

  if (!token || !rolUsuario) {
    return <Navigate to="/" replace />;
  }

  const rutaPropia = RUTAS_INICIO[rolUsuario] || '/';

  if (rolesPermitidos.length > 0 && !rolesPermitidos.includes(rolUsuario)) {
    return <Navigate to={rutaPropia} replace />;
  }

  return children;
}