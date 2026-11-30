"""Capa Controlador (MVC): Reglas RBAC y sanitización XSS."""

import re
from functools import wraps
from typing import Any, Callable, Dict, Optional, Set

import bleach
from django.http import JsonResponse

RBAC_MATRIX: Dict[str, Dict[str, Set[str]]] = {
    "FINANZAS": {
        "finanzas_costos": {"C", "R", "U", "D"},
        "inventario_bodega": {"R"},
        "obras_mantencion": {"R"},
        "usuarios_roles": set(),
        "autorizaciones": {"C", "R"},
    },
    "SUPERVISOR_OBRAS": {
        "obras_mantencion": {"C", "R", "U", "D"},
        "inventario_bodega": {"C", "R", "U", "D"},
        "finanzas_costos": set(),
        "usuarios_roles": set(),
        "autorizaciones": {"C", "R"},
    },
    "BODEGUERO": {
        "inventario_bodega": {"C", "R", "U", "D"},
        "obras_mantencion": {"R"},
        "finanzas_costos": set(),
        "usuarios_roles": set(),
        "autorizaciones": {"C", "R"},
    },
    "TECNICO": {
        "inventario_bodega": {"R", "U"},
        "obras_mantencion": {"C", "R", "U"},
        "finanzas_costos": set(),
        "usuarios_roles": set(),
        "autorizaciones": {"C", "R"},
    },
    "ADMIN_TI": {
        "finanzas_costos": {"C", "R", "U", "D"},
        "inventario_bodega": {"C", "R", "U", "D"},
        "obras_mantencion": {"C", "R", "U", "D"},
        "usuarios_roles": {"C", "R", "U", "D"},
        "autorizaciones": {"C", "R", "U", "D"},
    },
}


def normalizar_rol_rbac(raw_role: Optional[str]) -> Optional[str]:
    """Mapea alias de Supabase ('ADMINISTRADOR', 'SUPERVISOR DE OBRAS') a claves de RBAC_MATRIX."""
    if not raw_role:
        return None
    txt = str(raw_role).strip().upper()
    if txt in RBAC_MATRIX:
        return txt
    if "ADMIN" in txt:
        return "ADMIN_TI"
    if "SUPERVIS" in txt:
        return "SUPERVISOR_OBRAS"
    if "BODEG" in txt:
        return "BODEGUERO"
    if "FINANZ" in txt:
        return "FINANZAS"
    if "TECNIC" in txt or "TÉCNIC" in txt:
        return "TECNICO"
    return txt


def sanitize_text_input(raw_text: str) -> str:
    """Limpia etiquetas o scripts peligrosos (prevención XSS)."""
    if not raw_text:
        return ""
    without_scripts = re.sub(
        r"<script\b[^>]*>.*?</script>",
        "",
        raw_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return bleach.clean(
        without_scripts,
        tags=["b", "i", "u", "p", "br"],
        attributes={},
        strip=True,
    )


def require_rbac(module: str, action: str) -> Callable:
    """Decorador que verifica rol y permiso CRUD según RBAC_MATRIX."""

    def decorator(view_func: Callable) -> Callable:
        @wraps(view_func)
        def _wrapped(request: Any, *args: Any, **kwargs: Any) -> JsonResponse:
            role = normalizar_rol_rbac(getattr(request, "jwt_role", None))
            if not role:
                return JsonResponse(
                    {"error": "No autenticado: falta rol JWT."}, status=401
                )
            request.jwt_role = role
            allowed = RBAC_MATRIX.get(role, {}).get(module, set())
            if action not in allowed:
                return JsonResponse(
                    {
                        "error": (
                            f"Acceso denegado para rol '{role}' en "
                            f"módulo '{module}' ({action})."
                        )
                    },
                    status=403,
                )
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator