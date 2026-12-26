// Datos efímeros del recorrido de ejemplo. Ninguna función de este módulo usa la API.
export const demo = new URLSearchParams(location.search).has('demo')
export const roles = {
  'Super Admin': '*',
  Dirección: 'inicio analytics negocio contabilidad costos-margen reportes-bi estado',
  Infraestructura:
    'inicio estado nodos cdn-manager origenes-media calidad versiones configuracion backups-releases logs-incidentes',
  Seguridad:
    'inicio seguridad-soc antipirateria antifraude sesiones dispositivos secretos-certs equipo logs-incidentes',
  Finanzas:
    'inicio negocio pagos planes contabilidad conciliacion impuestos comisiones royalties costos-margen reportes-bi',
  Legal: 'inicio licencias privacidad legal-contratos compliance geopoliticas edades equipo',
  Comercial: 'inicio vendedores atribucion-ventas comisiones b2b-partners planes negocio',
  Vendedor: 'inicio vendedores atribucion-ventas comisiones',
  Editorial:
    'inicio catalogo peliculas series animados editor subida portada calendario canales edades catalogo-qc pruebas',
  Marketing: 'inicio analytics campanas pruebas portada atribucion-ventas',
  Soporte: 'inicio soporte usuarios cliente dispositivos sesiones calidad',
  Analista: 'inicio analytics calidad reportes-bi pruebas',
  Auditor: 'inicio equipo contabilidad compliance logs-incidentes',
}
export const session = { role: 'Super Admin', zone: 'UTC', env: 'Staging', language: 'Español' }
export const allowed = (id) =>
  session.role === 'Super Admin' || roles[session.role].split(' ').includes(id.split('/')[0])
export const readOnly = (id) =>
  ['Dirección', 'Analista', 'Auditor'].includes(session.role) ||
  (id === 'planes' && session.role !== 'Super Admin') ||
  (id === 'comisiones' && !['Super Admin', 'Finanzas'].includes(session.role))
export const fold = (value) =>
  String(value)
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
export const changes = []
export const pending = []
export const stamp = () => new Date().toLocaleString('es', { timeZone: session.zone === 'UTC' ? 'UTC' : undefined })
export function record(action, subject, before, after, reason = '') {
  changes.unshift([
    stamp(),
    session.role,
    action,
    subject,
    '192.0.2.41',
    reason,
    JSON.stringify({ antes: before, después: after }),
  ])
}

export const list = (title, columns, rows, options = {}) => ({
  title,
  columns: columns.split('|'),
  // Varias vistas comparten cartera, aprobaciones y auditoría, incluidas las altas nuevas.
  rows: rows.every(Array.isArray) ? rows : rows.map((r) => (typeof r === 'string' ? r.split('|') : r)),
  ...options,
})
export const task = (name, fields = {}, status, dual = false) => ({ name, fields, status, dual })
export const reason = { Motivo: '' }
export const approval = (name, status, fields = {}) => task(name, { ...fields, ...reason }, status, true)
export const plan = ['Casa', 'Premium', 'Individual']
export const territory = ['México', 'Colombia', 'España', 'Brasil', 'Argentina', 'Chile', 'EE. UU.']
export const platforms = [
  'Roku',
  'Android TV',
  'PWA',
  'Samsung Tizen',
  'LG webOS',
  'Apple tvOS',
  'iOS',
  'Android móvil',
  'Fire TV',
]
export const gateways = [
  'Stripe',
  'MercadoPago',
  'PayPal',
  'Apple IAP',
  'Google Play',
  'Roku Pay',
  'Transferencia',
  'Efectivo',
  'PayU',
  'dLocal',
  'Kushki',
  'PSE',
  'PIX',
  'OXXO',
]
export const cadence = ['Mensual', 'Trimestral', 'Anual', 'Semanal']
export const channels = ['Slack', 'Telegram', 'Email', 'PagerDuty', 'Webhook']
export const states = ['Activo', 'Pendiente', 'Trial activo', 'En mora', 'Pausado', 'Suspendido', 'Baneado']
export const start = 'datetime-local:2026-12-28T10:00'
export const end = 'datetime-local:2027-01-31T23:59'
export const money = (n) => new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'USD' }).format(n)
export const clients = [
  'Sofía Torres|0842|Casa|México|Activo|2027-01-18|Stripe|Ana Ruiz',
  'Nicolás Vera|0843|Individual|Colombia|En mora|2026-12-18|MercadoPago|Luis Ortiz',
  'Elena Pardo|0844|Premium|España|Pausado|2027-02-12|PayPal|Ana Ruiz',
  'Mateo Ruiz|0845|Casa|México|Pendiente|2027-01-24|Roku Pay|Ana Ruiz',
  'Julia Vidal|0846|Casa|Argentina|Trial activo|2026-12-30|Google Play|Luis Ortiz',
  'Luis Mora|0847|Individual|México|Suspendido|2026-12-12|Efectivo|Ana Ruiz',
  'Daniel Paz|0848|Premium|España|Baneado|2026-12-02|Apple IAP|Luis Ortiz',
  'Lina Correa|0849|Casa|Colombia|Pendiente|2027-01-27|Stripe|Ana Ruiz',
].map((line, i) => {
  const parts = line.split('|')
  const user = fold(parts[0]).replace(' ', '.')
  return [
    ...parts,
    user,
    user + '@example.com',
    '+52 55 •••• 00' + (10 + i),
    '192.0.2.' + (20 + i),
    'CINE' + (10 + i),
    '2026-10-' + (10 + i),
  ]
})
export const clientColumns =
  'Cliente|ID|Plan|País|Estado|Vencimiento|Pago|Vendedor|Usuario|Correo|Teléfono|IP|Cupón|Registro'
export const own = (r) => session.role !== 'Vendedor' || r.includes('Ana Ruiz')
