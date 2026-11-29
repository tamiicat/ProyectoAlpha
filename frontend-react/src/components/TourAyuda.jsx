import React from 'react';
import { useLocation } from 'react-router-dom';
import { driver } from 'driver.js';
import 'driver.js/dist/driver.css';

const normalizarRol = (rolCrudo) => {
    const texto = String(rolCrudo || '').toLowerCase();
    if (texto.includes('admin')) return 'admin';
    if (texto.includes('bodeg')) return 'bodeguero';
    if (texto.includes('tecnic') || texto.includes('técnic')) return 'tecnico';
    if (texto.includes('finanz')) return 'finanzas';
    if (texto.includes('supervis')) return 'supervisor';
    return 'admin';
};

const PASOS_POR_ROL = {
    admin: [
        {
            popover: {
                title: 'Panel Administrador (Control Global)',
                description:
                    'Tienes acceso completo a los 20 módulos del Sistema FYAG. Desde aquí supervisas inventario, operaciones en terreno, finanzas, usuarios y auditoría.'
            }
        },
        {
            popover: {
                title: 'Alertas y Contador de Autorizaciones',
                description:
                    'Como Administrador, eres el único perfil habilitado para aprobar o rechazar cambios sensibles. El Dashboard y el menú lateral muestran alertas y un contador en tiempo real con las solicitudes pendientes.'
            }
        },
        {
            popover: {
                title: 'Filtro por Bodega e Indicadores (KPIs)',
                description:
                    'Puedes filtrar los indicadores por bodega específica para monitorear stock óptimo, alertas preventivas/críticas y valorización estimada en CLP.'
            }
        },
        {
            popover: {
                title: 'Ayuda Contextual y Accesibilidad',
                description:
                    'En cualquier módulo puedes volver a presionar este botón (?) para ver instrucciones específicas de esa pantalla, o usar el widget inferior para ajustar texto y contraste.'
            }
        }
    ],
    bodeguero: [
        {
            popover: {
                title: 'Panel Bodeguero (Logística e Inventario)',
                description:
                    'Gestiona existencias, recepciones de compra, despachos a obra, mermas, escáner de códigos de barras y consulta del Cardex.'
            }
        },
        {
            popover: {
                title: 'Control de Cambios Sensibles',
                description:
                    'Si necesitas editar o eliminar artículos, categorías o ubicaciones, el sistema te pedirá una justificación obligatoria y enviará la solicitud al Administrador para su aprobación.'
            }
        },
        {
            popover: {
                title: 'Semáforo de Stock y Escáner',
                description:
                    'Monitorea alertas de stock bajo/crítico desde el inicio y utiliza el Escáner para consultar fichas rápidamente desde computador o celular.'
            }
        }
    ],
    tecnico: [
        {
            popover: {
                title: 'Panel Técnico (Operaciones en Terreno)',
                description:
                    'Desde tu panel móvil puedes revisar obras asignadas, solicitar materiales en relación 1 a N, registrar diagnósticos técnicos y reportar mermas.'
            }
        },
        {
            popover: {
                title: 'Solicitudes con Stock en Tiempo Real',
                description:
                    'Al crear una solicitud de artículos podrás verificar la disponibilidad física en bodega antes de enviarla a validación.'
            }
        }
    ],
    finanzas: [
        {
            popover: {
                title: 'Panel Finanzas (Comercial y Contable)',
                description:
                    'Administra compras, facturas con cálculo automático de IVA (19%), proveedores, clientes y reportes financieros exportables a Excel (CSV) y PDF.'
            }
        },
        {
            popover: {
                title: 'Justificación Obligatoria en Entidades',
                description:
                    'Cualquier modificación o desactivación de proveedores o clientes requiere ingresar un motivo escrito y queda pendiente de aprobación del Administrador.'
            }
        }
    ],
    supervisor: [
        {
            popover: {
                title: 'Panel Supervisor de Obras (Control Operativo)',
                description:
                    'Supervisa Gestión de Obras y sus observaciones, consulta Inventario, audita el Cardex, revisa Mermas, Diagnósticos Técnicos y Reporte Financiero.'
            }
        },
        {
            popover: {
                title: 'Modificaciones Sujetas a Autorización',
                description:
                    'Para editar o eliminar una obra debes ingresar una justificación obligatoria. El cambio queda pendiente hasta que el Administrador lo apruebe.'
            }
        }
    ]
};

const GUIA_POR_RUTA = {
    '/crear-cuenta': [
        {
            popover: {
                title: 'Crear Cuenta de Usuario',
                description:
                    'Registra nuevos colaboradores ingresando nombres, apellidos, RUT, correo, usuario, contraseña y su rol operativo (Administrador, Bodeguero, Técnico, Finanzas o Supervisor).'
            }
        }
    ],
    '/gestion-usuarios': [
        {
            popover: {
                title: 'Gestión de Usuarios y Roles',
                description:
                    'Consulta el directorio de cuentas, filtra por rol o busca por nombre, RUT o correo. La desactivación utiliza borrado lógico (activo = false) para conservar el historial de auditoría.'
            }
        },
        {
            popover: {
                title: 'Justificación Obligatoria',
                description:
                    'Al editar o desactivar una cuenta, el sistema despliega un modal de justificación obligatoria. Si el perfil requiere validación, el cambio queda pendiente de aprobación sin aplicarse de inmediato.'
            }
        }
    ],
    '/autorizaciones': [
        {
            popover: {
                title: 'Bandeja de Autorizaciones (Exclusivo Administrador)',
                description:
                    'Aquí se centralizan las validaciones del sistema divididas en dos pestañas: "Solicitudes de Artículos" (requerimientos para obras) y "Autorizaciones de Registros" (ediciones o bajas sensibles).'
            }
        },
        {
            popover: {
                title: 'Revisión de Justificación y Resolución',
                description:
                    'Cada solicitud muestra el motivo obligatorio ingresado por el solicitante y los datos propuestos. Al aprobar, el cambio se aplica en la base de datos; al rechazar, el registro original permanece intacto.'
            }
        }
    ],
    '/inventario': [
        {
            popover: {
                title: 'Control de Inventario y Semáforo',
                description:
                    'Filtra artículos por texto, categoría, ubicación o estado de stock (Óptimo, Bajo, Crítico) y ajusta la cantidad de filas por página (10, 15, 25 o 50). En móvil la tabla se adapta automáticamente a tarjetas.'
            }
        },
        {
            popover: {
                title: 'Edición y Eliminación Protegida',
                description:
                    'Cualquier modificación o baja de un artículo exige ingresar una justificación obligatoria. Para roles no exentos, la solicitud se envía al panel de Autorizaciones antes de reflejarse en el inventario.'
            }
        }
    ],
    '/gestionar-inventario': [
        {
            popover: {
                title: 'Añadir Nuevo Artículo',
                description:
                    'Registra insumos indicando nombre, código de barras/SKU, categoría, bodega/ubicación, unidad de medida, precio unitario, stock inicial y umbral de stock crítico.'
            }
        }
    ],
    '/gestion-catalogos': [
        {
            popover: {
                title: 'Categorías y Bodegas',
                description:
                    'Administra las categorías de productos y ubicaciones físicas del inventario. Editar o desactivar registros solicita justificación obligatoria y queda sujeto a aprobación del Administrador si el rol no está exento.'
            }
        }
    ],
    '/cardex': [
        {
            popover: {
                title: 'Cardex Inalterable y Trazabilidad',
                description:
                    'Bitácora histórica de solo inserción (append-only). Incluye buscador, paginación y filtros por tipo de movimiento: Ingreso, Salida, Merma, Ajuste, Modificación y Eliminación.'
            }
        },
        {
            popover: {
                title: 'Detalle de Despacho, Factura y Exportación',
                description:
                    'Cada registro muestra trazabilidad hacia su Detalle de Despacho o Detalle de Factura cuando corresponde, además de permitir imprimir o guardar el historial en PDF.'
            }
        }
    ],
    '/escaner': [
        {
            popover: {
                title: 'Escáner de Códigos de Barras',
                description:
                    'Escanea con la cámara del dispositivo, lector USB o digita el SKU/código de barras para consultar al instante la ubicación, precio y stock disponible de un artículo.'
            }
        }
    ],
    '/registrar-merma': [
        {
            popover: {
                title: 'Registrar Merma',
                description:
                    'Reporta pérdidas, daños, roturas o vencimientos indicando artículo, cantidad, motivo y justificación técnica. El sistema descuenta el stock y registra automáticamente el movimiento en el Cardex.'
            }
        }
    ],
    '/ver-mermas': [
        {
            popover: {
                title: 'Historial de Mermas',
                description:
                    'Consulta y filtra todas las mermas registradas por motivo, artículo o responsable para auditar pérdidas de bodega.'
            }
        }
    ],
    '/solicitar-articulo': [
        {
            popover: {
                title: 'Solicitar Artículos para Obra',
                description:
                    'Selecciona la obra destino, agrega uno o varios artículos verificando el stock disponible en tiempo real e incluye una justificación antes de enviar la solicitud.'
            }
        }
    ],
    '/despacho': [
        {
            popover: {
                title: 'Módulo de Despacho',
                description:
                    'Registra la entrega física de materiales desde bodega hacia obras y clientes. Al confirmar, se descuenta el stock, se actualiza el estado del despacho y se genera el movimiento de salida en el Cardex.'
            }
        }
    ],
    '/recepcion': [
        {
            popover: {
                title: 'Recepción de Compra',
                description:
                    'Confirma el ingreso físico de mercadería asociada a una factura de proveedor, registrando fechas de entrega/recepción, firma y observaciones.'
            }
        }
    ],
    '/gestion-obras': [
        {
            popover: {
                title: 'Gestión de Obras y Observaciones',
                description:
                    'Administra proyectos activos (instalación, reparación o diagnóstico), visualiza el resumen de observaciones directamente en la tabla y abre el historial detallado de cada obra.'
            }
        },
        {
            popover: {
                title: 'Cambios con Justificación Obligatoria',
                description:
                    'Editar o eliminar una obra no aplica el cambio de inmediato: abre un cuadro de justificación obligatoria y remite la solicitud al Administrador para su aprobación.'
            }
        }
    ],
    '/diagnostico': [
        {
            popover: {
                title: 'Diagnóstico Técnico',
                description:
                    'Documenta evaluaciones en terreno, fallas detectadas y recomendaciones técnicas vinculadas a cada obra y responsable.'
            }
        }
    ],
    '/modulo-compras': [
        {
            popover: {
                title: 'Módulo de Compras',
                description:
                    'Registra compras seleccionando proveedor, bodega destino, número de factura e ítems. El sistema calcula automáticamente el monto Neto, IVA (19%) y Total Bruto.'
            }
        }
    ],
    '/gestion-facturas': [
        {
            popover: {
                title: 'Gestión de Facturas',
                description:
                    'Busca facturas por folio o proveedor, revisa el desglose de artículos y montos, y navega mediante paginación estandarizada.'
            }
        }
    ],
    '/reporte-financiero': [
        {
            popover: {
                title: 'Reporte Financiero y Exportación',
                description:
                    'Revisa el balance de ingresos, egresos y saldo neto en CLP. Filtra movimientos, selecciona registros y exporta directamente a Excel (CSV) o imprime en PDF.'
            }
        }
    ],
    '/gestion-proveedores': [
        {
            popover: {
                title: 'Directorio de Proveedores',
                description:
                    'Gestiona los datos tributarios y de contacto de proveedores. Toda modificación o desactivación exige justificación obligatoria previa a su aprobación.'
            }
        }
    ],
    '/gestion-clientes': [
        {
            popover: {
                title: 'Directorio de Clientes',
                description:
                    'Administra los clientes vinculados a las obras. Las ediciones y bajas lógicas requieren ingresar una justificación obligatoria y pasan por validación superior cuando corresponde.'
            }
        }
    ]
};

export default function TourAyuda({ rol }) {
    const location = useLocation();

    const obtenerRolActivo = () => {
        if (rol) return normalizarRol(rol);
        try {
            const guardado = JSON.parse(localStorage.getItem('usuarioFYAG') || '{}');
            return normalizarRol(guardado.rol || guardado.role || 'admin');
        } catch {
            return 'admin';
        }
    };

    const iniciarGuia = () => {
        const ruta = location.pathname;
        const esDashboard = ['/admin', '/bodeguero', '/tecnico', '/finanzas', '/supervisor'].includes(ruta);
        const rolActual = obtenerRolActivo();

        const pasos = esDashboard
            ? (PASOS_POR_ROL[rolActual] || PASOS_POR_ROL.admin)
            : (GUIA_POR_RUTA[ruta] || [
                {
                    popover: {
                        title: 'Ayuda Contextual FYAG',
                        description:
                            'Utiliza el menú lateral para navegar entre tus módulos habilitados. Recuerda que las modificaciones o eliminaciones sensibles solicitan justificación obligatoria.'
                    }
                }
            ]);

        const tour = driver({
            showProgress: true,
            allowClose: true,
            nextBtnText: 'Siguiente',
            prevBtnText: 'Anterior',
            doneBtnText: 'Entendido',
            progressText: '{{current}} de {{total}}',
            steps: pasos
        });

        tour.drive();
    };

    return (
        <button
            type="button"
            onClick={iniciarGuia}
            title="Guía Interactiva (?)"
            aria-label="Abrir guía interactiva de ayuda"
            className="btn shadow-lg d-flex align-items-center justify-content-center d-print-none"
            style={{
                position: 'fixed',
                bottom: '84px',
                right: '24px',
                width: '48px',
                height: '48px',
                borderRadius: '50%',
                backgroundColor: '#1B2E42',
                color: '#FFFFFF',
                border: '2px solid #FFFFFF',
                zIndex: 1040,
                fontSize: '1.25rem',
                fontWeight: 'bold'
            }}
        >
            ?
        </button>
    );
}