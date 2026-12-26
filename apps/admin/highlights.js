import { esc, icon, progress, detail, box, label, line } from './ui.js'
import { pending } from './model.js'

// Los resúmenes comparten los registros con las tablas y sus formularios.
export function highlights(route, pane, rows) {
  const cards = (entries) =>
    `<div class="x-summary">${entries
      .map(([name, value, glyph]) => `<div>${icon(glyph)}${detail(esc(name), esc(value))}</div>`)
      .join('')}</div>`
  const count = (status) => rows.filter((r) => r.at(-1) === status).length
  const sum = (column) => rows.reduce((n, r) => n + (Number(r[column]) || 0), 0)
  switch (route + '/' + pane) {
    case 'atribucion-ventas/Enlaces y QR':
      return cards([
        ['Campañas activas', count('Activo'), 'share-network'],
        ['Límite de canjes', sum(4), 'ticket'],
        ['Vencidas', count('Vencido'), 'clock-counter-clockwise'],
      ])
    case 'comisiones/Liquidaciones':
      return cards([
        ['Liquidación del mes', '$' + sum(4).toFixed(2), 'wallet'],
        ['Por aprobar', count('Pendiente'), 'clock-counter-clockwise'],
        ['Pagadas', count('Pagada'), 'check-circle'],
      ])
    case 'b2b-partners/Empresas':
      return cards([
        ['Cuentas activas', count('Activo'), 'users'],
        ['Licencias en uso', sum(2), 'identification-card'],
        ['Disponibles', sum(3) - sum(2), 'stack'],
      ])
    case 'conciliacion/Liquidaciones':
      return cards([
        ['Liquidaciones', rows.length, 'bank'],
        ['Conciliadas', count('Conciliado'), 'check-circle'],
        ['Con diferencia', count('Discrepancia'), 'warning-circle'],
      ])
    case 'impuestos/Jurisdicciones':
      return cards([
        ['Jurisdicciones', rows.length, 'globe'],
        ['Reglas activas', count('Activo'), 'seal-check'],
        ['Por revisar', count('Pendiente'), 'receipt'],
      ])
    case 'royalties/Contratos':
      return cards([
        ['Titulares', rows.length, 'film-strip'],
        ['Por aprobar', count('Pendiente'), 'clock-counter-clockwise'],
        ['Programadas', count('Programado'), 'calendar-check'],
      ])
    case 'legal-contratos/Documentos':
      return cards([
        ['Versiones', rows.length, 'newspaper'],
        ['Vigentes', count('Publicado'), 'seal-check'],
        ['Borradores', count('Borrador'), 'pencil-simple'],
      ])
    case 'compliance/Retención':
      return cards([
        ['Políticas', rows.length, 'shield-check'],
        ['Purga más próxima', '28 dic · 02:00', 'clock-counter-clockwise'],
        ['Datos protegidos', count('Protegido'), 'lock'],
      ])
    case 'geopoliticas/Disponibilidad':
      return cards([
        ['Países habilitados', rows.filter((r) => r[1] === 'Activo').length, 'globe'],
        ['Portabilidad UE', count('UE'), 'share-network'],
        ['En pausa', rows.filter((r) => r[1] === 'Pausado').length, 'pause'],
      ])
    case 'antipirateria/Detecciones':
      return cards([
        ['En revisión', count('Revisar'), 'eye'],
        ['Casos críticos', count('Crítico'), 'warning-circle'],
        ['Bloqueados', count('Bloqueado'), 'lock'],
      ])
    case 'antifraude/Revisión':
      return cards([
        ['Alto riesgo', count('Crítico'), 'warning-circle'],
        ['Pendientes', count('Pendiente'), 'clock-counter-clockwise'],
        ['Rechazados', count('Rechazado'), 'shield-check'],
      ])
    case 'secretos-certs/Inventario':
      return cards([
        ['Referencias', rows.length, 'key'],
        ['Vigentes', count('Vigente'), 'seal-check'],
        ['Vencen en 14 días', count('Por vencer'), 'warning-circle'],
      ])
    case 'cdn-manager/Tráfico':
      return `<div class="x-funnel">${rows
        .map((r) =>
          box(
            '',
            line(icon('globe'), label(esc(r[1]))) +
              progress(esc(r[0]), esc(r[2]) + ' %', Number(r[2])) +
              line(esc(r[4]), esc(r[6])),
          ),
        )
        .join('')}</div>`
    case 'configuracion/Parámetros':
      return cards([
        ['Parámetros activos', count('Activo'), 'sliders-horizontal'],
        [
          'En revisión',
          pending.filter((r) => r[4] === 'Pendiente' && r[0] === 'Proponer cambio').length,
          'shield-check',
        ],
        ['Programados', count('Programado'), 'calendar-check'],
      ])
    case 'backups-releases/Copias':
      return cards([
        ['Copia más reciente', '26 dic · 04:00', 'stack'],
        ['Restauraciones válidas', count('Verificado'), 'check-circle'],
        ['Pruebas pendientes', count('Pendiente'), 'clock-counter-clockwise'],
      ])
    case 'logs-incidentes/Registros':
      return cards([
        ['Eventos', rows.length, 'list-numbers'],
        ['Solicitudes', new Set(rows.map((r) => r[3])).size, 'share-network'],
        ['Sesiones', new Set(rows.map((r) => r[4])).size, 'devices'],
      ])
    case 'monetizacion-avanzada/TVOD y eventos':
      return cards([
        ['Ofertas activas', count('Activo'), 'ticket'],
        ['Eventos PPV', rows.filter((r) => r[1] === 'PPV').length, 'broadcast'],
        ['Programados', count('Programado'), 'calendar-check'],
      ])
    case 'reportes-bi/Informes':
      return cards([
        ['Reportes', rows.length, 'chart-line-up'],
        ['Programados', count('Programado'), 'calendar-check'],
        ['Próximo envío', 'Lun · 08:00', 'envelope'],
      ])
    case 'integraciones/Servicios':
      return cards([
        ['Conectadas', count('Conectado') + count('Verificado'), 'share-network'],
        ['Degradadas', count('Degradado'), 'warning-circle'],
        ['Pendientes', count('Pendiente'), 'clock-counter-clockwise'],
      ])
    default:
      return ''
  }
}
