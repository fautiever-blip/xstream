import {
  list,
  task,
  approval,
  reason,
  territory,
  plan,
  end,
  start,
  clients,
  clientColumns,
  own,
  money,
  session,
  gateways,
  stamp,
} from './model.js'

export const sellers = ['Ana Ruiz', 'Luis Ortiz', 'Red Norte', 'Atlas Media']
const network = [
  ['Ana Ruiz', 'Vendedor', 'Red Norte', '24', '18', '30', '120', 'Activo'],
  ['Luis Ortiz', 'Afiliado', 'Red Norte', '16', '11', '25', '0', 'En mora'],
  ['Red Norte', 'Sub-reseller', 'Atlas Media', '40', '29', '60', '640', 'Activo'],
  ['Atlas Media', 'Master reseller', 'Directo', '62', '45', '80', '1500', 'Activo'],
]
const seller = { Vendedor: sellers }
const commissions = ['Primera venta (%)', 'Recurrente (%)', 'Meta de altas', 'Bono (USD)']
const campaign = {
  Código: '',
  ...seller,
  Canal: ['Punto físico', 'Influencer', 'Campaña', 'Vendedor'],
  Nombre: '',
  Límite: 100,
  Desde: start,
  Hasta: end,
}
const balance = (name) => network.find((r) => r[0] === name)
function movement(name, amount, description) {
  const seller = balance(name)
  seller[6] = String(+seller[6] + amount)
  const items = commercial.vendedores.panes.Billetera.rows
  items.unshift([
    'CR-' + (178 + items.length),
    name,
    description,
    (amount > 0 ? '+' : '') + amount,
    stamp(),
    'Aplicado',
  ])
}
const credits = task('Comprar créditos', {
  Paquete: ['25', '50', '100', '250'],
  Medio: ['Transferencia', 'Tarjeta', 'Saldo'],
})
credits.apply = (r, v) => movement(r[0], Number(v.Paquete), 'Paquete · ' + v.Medio)
const activate = task('Activar cliente', { Plan: plan, Créditos: 1 }, 'Activo')
activate.check = (r, v) => {
  const seller = balance(r[7])
  if (!seller || seller[7] === 'En mora') return 'Activa la cuenta del vendedor antes de continuar.'
  return +v.Créditos > +seller[6] ? 'Saldo insuficiente' : ''
}
activate.apply = (r, v) => movement(r[7], -Number(v.Créditos), 'Activación · ' + v.Plan)
const payout = task('Registrar pago', { Referencia: '', Fecha: 'date:2026-12-30' }, 'Pagada')
payout.when = (r) => r[5] === 'Aprobada'
const approve = approval('Aprobar liquidación', 'Aprobada')
approve.when = (r) => r[5] === 'Pendiente'

export const commercial = {
  vendedores: {
    metrics: () =>
      session.role === 'Vendedor'
        ? [
            ['Mis altas', balance('Ana Ruiz')[3], 'user-plus', 'Meta de 30'],
            ['Renovaciones', '18', 'repeat'],
            ['Por vencer', '2', 'clock-counter-clockwise'],
            ['Créditos', balance('Ana Ruiz')[6], 'wallet'],
          ]
        : [
            ['Altas del mes', '62', 'user-plus', '+ 12 % vs. noviembre', 'good'],
            ['Renovaciones', '45', 'repeat', '72,6 % de la cartera'],
            [
              'Créditos',
              network.reduce((n, r) => n + Number(r[6]), 0).toLocaleString('es-MX'),
              'wallet',
              'Saldo prepago',
            ],
            [
              'En mora',
              network.filter((r) => r[7] === 'En mora').length,
              'warning-circle',
              'Activaciones bloqueadas',
              'warn',
            ],
          ],
    panes: {
      'Red comercial': list(
        'Vendedores y distribuidores',
        'Nombre|Nivel|Depende de|Altas|Renovaciones|Meta|Créditos|Estado',
        network,
        {
          avatar: true,
          filters: ['Nivel', 'Estado'],
          scope: own,
          bars: ['Altas', 'Meta'],
          hide: ['Renovaciones'],
          create: task('Nuevo vendedor', {
            Nombre: '',
            Nivel: ['Vendedor', 'Master reseller', 'Sub-reseller', 'Distribuidor', 'Agencia', 'Afiliado'],
            'Depende de': ['Directo', ...sellers],
            Meta: 30,
            Créditos: 50,
            Correo: 'email:',
          }),
          actions: [
            credits,
            task('Asignar cupo', { Créditos: 100, Meta: 30 }),
            task('Regularizar saldo', reason, 'Activo'),
          ],
          related: ['atribucion-ventas', 'comisiones'],
        },
      ),
      Cartera: list('Clientes y vencimientos', clientColumns, clients, {
        filters: ['Estado', 'Plan', 'Vencimiento'],
        scope: own,
        avatar: true,
        hide: clientColumns.split('|').slice(8),
        create: task('Registrar cliente', {
          Cliente: '',
          Plan: plan,
          País: territory,
          ...seller,
          Correo: 'email:',
          Vencimiento: 'date:2027-01-31',
        }, 'Pendiente'),
        actions: [activate, task('Renovar', { Vencimiento: 'date:2027-02-28' }, 'Activo')],
        related: ['usuarios'],
      }),
      Billetera: list(
        'Movimientos de créditos',
        'Referencia|Vendedor|Movimiento|Créditos|Fecha|Estado',
        [
          'CR-180|Ana Ruiz|Paquete de activación|+ 100|24 dic|Acreditado',
          'CR-179|Ana Ruiz|Renovación · Casa|− 1|23 dic|Aplicado',
          'CR-178|Luis Ortiz|Compra a crédito|+ 50|20 dic|En mora',
        ],
        {
          scope: own,
          filters: ['Vendedor'],
          note: 'La mora bloquea nuevas activaciones hasta que se regularice el saldo.',
          create: {
            ...task('Comprar paquete', { ...seller, ...credits.fields }, 'Acreditado'),
            apply: (r, v) => {
              const account = balance(v.Vendedor)
              account[6] = String(+account[6] + Number(v.Paquete))
              r[2] = 'Paquete · ' + v.Medio
              r[3] = '+' + v.Paquete
              r[4] = stamp()
            },
          },
        },
      ),
    },
  },
  'atribucion-ventas': {
    panes: {
      'Enlaces y QR': list(
        'Campañas de adquisición',
        'Código|Vendedor|Canal|Nombre|Límite|Hasta|Estado',
        [
          'CINE10|Ana Ruiz|Punto físico|Cine Centro|500|2027-01-31|Activo',
          'PREMIERE|Ana Ruiz|Influencer|Estrenos|250|2027-02-28|Activo',
          'NORTE|Luis Ortiz|Campaña|Invierno|120|2026-12-10|Vencido',
        ],
        {
          create: task('Crear enlace', campaign),
          scope: own,
          qr: true,
          filters: ['Canal', 'Vendedor'],
          actions: [task('Editar vigencia', { Límite: 200, Hasta: end }), task('Desactivar', reason, 'Inactivo')],
          related: ['comisiones', 'antifraude'],
        },
      ),
      Conversión: list(
        'Del escaneo a la renovación',
        'Campaña|Vendedor|Escaneos|Registros|Pruebas|Pagos|M2|M3',
        [
          'CINE10|Ana Ruiz|840|461|411|203|154|118',
          'PREMIERE|Ana Ruiz|450|223|202|120|84|65',
          'NORTE|Luis Ortiz|230|145|104|70|32|14',
        ],
        { scope: own, funnel: 2 },
      ),
      Validación: list(
        'Control de atribución',
        'Regla|Ventana (días)|Estado',
        ['Pago efectivo|0|Activo', 'Reembolsos y contracargos|30|Activo', 'Una comisión por alta|90|Activo'],
        {
          actions: [
            task('Configurar', {
              'Ventana (días)': 30,
              'Exigir pago efectivo': true,
              'Recuperar comisión ante contracargo': true,
            }),
          ],
        },
      ),
    },
  },
  comisiones: {
    panes: {
      Liquidaciones: list(
        'Estados de cuenta · Diciembre',
        'Vendedor|Altas|Recurrentes|Ajustes|Neto USD|Estado',
        [
          'Ana Ruiz|$310|$90|− $12|388.00|Pendiente',
          'Luis Ortiz|$205|$62|− $8|259.00|Aprobada',
          'Red Norte|$580|$144|− $30|694.00|Pagada',
        ],
        {
          avatar: true,
          scope: own,
          filters: ['Estado'],
          actions: [approve, payout],
          related: ['contabilidad', 'vendedores'],
          note: 'Finanzas valida cada liquidación antes del pago. Los contracargos descuentan la comisión del siguiente corte.',
        },
      ),
      'Metas y bonos': list(
        'Escalas de comisión',
        ['Nivel', ...commissions, 'Contracargos'].join('|'),
        ['Base|10|3|20|50|Recuperar', 'Oro|12|4|40|125|Recuperar', 'Platino|15|5|65|250|Recuperar'],
        {
          actions: [
            task('Editar escala', {
              ...Object.fromEntries(commissions.map((c) => [c, 10])),
              Contracargos: ['Recuperar', 'Revisión manual'],
            }),
          ],
        },
      ),
    },
  },
  'b2b-partners': {
    panes: {
      Empresas: list(
        'Cuentas corporativas',
        'Empresa|Sector|Activas|Cupo|Facturación|Estado',
        [
          'Hotel Riviera|Hotel|182|200|Net-30|Activo',
          'Andes Fibra|ISP|840|1200|Net-60|Activo',
          'Punto Fit|Gimnasio|48|50|Net-30|Pendiente',
          'Nova Móvil|Operador|930|1500|Carrier billing|Activo',
        ],
        {
          bars: ['Activas', 'Cupo'],
          filters: ['Sector'],
          create: task('Nueva cuenta', {
            Empresa: '',
            Sector: ['Hotel', 'ISP', 'Operador', 'Gimnasio'],
            Cupo: 100,
            Facturación: ['Net-30', 'Net-60', 'Carrier billing'],
            Paquete: ['Bundle', 'Volumen'],
            Contacto: 'email:',
          }),
          actions: [
            task(
              'Asignar licencias',
              { Activas: 50, Cupo: 100, Plan: plan, Facturación: ['Net-30', 'Net-60', 'Carrier billing'] },
              'Activo',
            ),
          ],
          related: ['impuestos', 'integraciones'],
        },
      ),
      Aprovisionamiento: list(
        'Portal de aprovisionamiento API',
        'Socio|Operación|Lote|Licencias|Estado',
        ['Andes Fibra|Alta|B-479|230|Completado', 'Nova Móvil|Renovación|B-480|128|Pendiente'],
        {
          create: task('Nuevo lote', {
            Socio: '',
            Operación: ['Alta', 'Baja', 'Renovación'],
            Licencias: 50,
            'Archivo CSV': 'file:',
          }),
          actions: [task('Validar lote', {}, 'Validado')],
        },
      ),
    },
  },
}

const lock = approval('Cerrar periodo', 'Bloqueado')
lock.when = (r) => r[4] !== 'Bloqueado'
const gross = [1299, 299.9, 99, 75.2, 452, 320.4, 122.6, 52]
const settlements = gateways.slice(0, 8).map((g, i) => {
  const delta = [0, 2.85, 0, -0.01, 0, 0, 5, 0][i]
  return [
    g,
    'ST-' + (701 + i),
    money(gross[i]),
    money(gross[i] - delta),
    money(delta),
    delta ? 'Discrepancia' : 'Conciliado',
  ]
})
const reconcile = task(
  'Conciliar',
  { Referencia: '', Ajuste: ['Comisión', 'Retención', 'Depósito', 'Redondeo'], ...reason },
  'Conciliado',
)
reconcile.when = (r) => r[5] !== 'Conciliado'
reconcile.apply = (r) => {
  r[3] = r[2]
  r[4] = money(0)
}
const royalty = task('Programar pago', { Fecha: 'date:2027-01-10', Referencia: '' }, 'Programado')
royalty.when = (r) => r[5] === 'Aprobada'
const margin = (name, rows) =>
  list(
    'Margen por ' + name.toLowerCase(),
    name + '|Ingresos|CDN|Transcodificación|Almacenamiento|Pasarelas|Licencias|Margen',
    rows.map(([item, revenue, ...costs]) => [
      item,
      ...[revenue, ...costs].map(money),
      (((revenue - costs.reduce((s, c) => s + c, 0)) / revenue) * 100).toFixed(1) + ' %',
    ]),
    { filters: [name], related: ['negocio', 'cdn-manager'] },
  )
export const finance = {
  contabilidad: {
    metrics: [
      ['Ingresos brutos', '$18.420', 'bank', 'Diciembre · USD'],
      ['Devengado', '$14.680', 'chart-line-up', '79,7 % del total'],
      ['Diferido', '$3.740', 'clock-counter-clockwise', 'Próximos periodos'],
      ['Descuadre', '$0,00', 'seal-check', 'Libro balanceado', 'good'],
    ],
    panes: {
      'Libro mayor': list(
        'Asientos de doble entrada',
        'Asiento|Concepto|Cuenta deudora|Debe|Cuenta acreedora|Haber',
        [
          ['Ingreso bruto', 'Bancos', 'Ventas', 1299],
          ['Descuentos', 'Descuentos', 'Clientes', 50],
          ['IVA', 'Clientes', 'IVA por pagar', 199],
          ['Pasarela', 'Gastos', 'Bancos', 38.4],
          ['Reembolso', 'Devoluciones', 'Bancos', 12.99],
          ['Contracargo', 'Disputas', 'Bancos', 16.99],
          ['Comisiones', 'Ventas', 'Por pagar', 388],
        ].map(([c, d, h, n], i) => ['AS-' + (2428 - i), c, d, money(n), h, money(n)]),
        {
          filters: ['Concepto'],
          note: 'Libro de solo lectura. Las correcciones se documentan en un asiento compensatorio.',
          related: ['conciliacion', 'impuestos'],
        },
      ),
      Reconocimiento: list(
        'Devengo mensual · ASC 606 / IFRS 15',
        'Contrato|Ciclo|Mes|Importe|Devengado|Diferido',
        [
          'XS-901|Anual|1 de 12|$120|$10|$110',
          'XS-901|Anual|2 de 12|$120|$20|$100',
          'XS-928|Trimestral|1 de 3|$45|$15|$30',
          'XS-928|Trimestral|2 de 3|$45|$30|$15',
        ],
        { filters: ['Ciclo'] },
      ),
      'Cierre mensual': list(
        'Periodos contables',
        'Periodo|Debe|Haber|Diferencia|Estado',
        ['Diciembre 2026|$18.420|$18.420|$0|Abierto', 'Noviembre 2026|$16.990|$16.990|$0|Bloqueado'],
        { actions: [lock] },
      ),
    },
  },
  conciliacion: {
    panes: {
      Liquidaciones: list(
        'Cruce de pasarelas y bancos',
        'Pasarela|Liquidación|Xstream|Depósito|Diferencia|Estado',
        settlements,
        {
          filters: ['Estado', 'Pasarela'],
          actions: [reconcile],
          create: task('Registrar depósito', {
            Pasarela: gateways,
            Liquidación: '',
            Xstream: 0,
            Depósito: 0,
            Comprobante: 'file:',
          }),
          related: ['pagos', 'contabilidad'],
        },
      ),
    },
  },
  impuestos: {
    panes: {
      Jurisdicciones: list(
        'Reglas fiscales',
        'Jurisdicción|Tributo|Tasa (%)|Emisión|Estado',
        [
          'México|IVA|16|CFDI|Activo',
          'Colombia|IVA|19|DIAN|Activo',
          'Chile|IVA|19|SII|Activo',
          'España|VAT|21|Verifactu|Pendiente',
        ],
        {
          create: task('Nueva regla', {
            Jurisdicción: territory,
            'Estado o región': '',
            Tributo: ['IVA', 'VAT', 'GST', 'Sales Tax'],
            'Tasa (%)': 16,
            Emisión: ['CFDI', 'DIAN', 'SII', 'Verifactu', 'Local'],
          }),
          actions: [task('Editar tasa', { 'Tasa (%)': 16, Desde: start }, 'Activo')],
        },
      ),
      'Exenciones B2B': list(
        'Certificados fiscales',
        'Empresa|Documento|Identificador|Hasta|Estado',
        ['Andes Fibra|NIT|•••804|2027-03-31|Vigente', 'Hotel Riviera|RFC|•••9K2|2026-12-29|Por vencer'],
        {
          create: task('Nueva exención', {
            Empresa: '',
            Documento: ['VAT ID', 'RFC', 'NIT'],
            Identificador: '',
            Hasta: end,
            Certificado: 'file:',
          }),
        },
      ),
      Facturación: list(
        'Declaración de diciembre',
        'Folio|Emisión|Moneda|Base|Impuesto|Total|Estado',
        ['XS-1048|CFDI|MXN|200|32|232|Timbrada', 'XS-1047|DIAN|COP|35000|6650|41650|Pendiente'],
        {
          filters: ['Emisión'],
          actions: [task('Emitir factura', {}, 'Emitida'), task('Nota de crédito', reason, 'Rectificada')],
        },
      ),
    },
  },
  royalties: {
    panes: {
      Contratos: list(
        'Liquidaciones a titulares',
        'Titular|Modelo|Minutos|Importe|Fecha|Estado',
        [
          'Atlas Films|Por minutos|85.000|$850|2027-01-10|Pendiente',
          'Prisma|Mínimo garantizado|42.600|$500|2027-01-14|Aprobada',
          'Alba TV|Tarifa fija|18.400|$320|2027-01-21|Pagada',
          'Estudio Sol|TVOD split|9.400|$115|2027-01-24|Pendiente',
        ],
        { filters: ['Modelo', 'Estado'], actions: [approve, royalty], related: ['licencias', 'contabilidad'] },
      ),
      Calendario: list(
        'Calendario de pagos',
        'Fecha|Titular|Contrato|Base|Tarifa|Estado',
        [
          '10 ene|Atlas Films|AT-24|85.000 min|$0,01 / min|Pendiente',
          '14 ene|Prisma|PR-65|Mínimo|$500|Aprobada',
          '24 ene|Estudio Sol|ES-18|$230|50 %|Pendiente',
        ],
        { actions: [task('Certificar reporte', { Responsable: '' }, 'Certificado')] },
      ),
    },
  },
  'costos-margen': {
    metrics: [
      ['Transferencia', '$0,018', 'share-network', 'CDN + salida / GB'],
      ['Codificación', '$0,042', 'film-strip', 'Por minuto'],
      ['Almacenamiento', '$0,021', 'stack', 'Por GB al mes'],
      ['Licencias', '$0,13', 'seal-check', 'Por hora vista'],
    ],
    panes: {
      Plan: margin('Plan', [
        ['Casa', 10131, 570, 211, 79, 304, 2250],
        ['Premium', 5526, 630, 104, 55, 166, 1150],
        ['Individual', 2763, 142, 64, 31, 83, 650],
      ]),
      País: margin('País', [
        ['México', 10500, 640, 155, 91, 315, 2100],
        ['Colombia', 4520, 354, 119, 32, 136, 1200],
        ['España', 3400, 348, 105, 42, 102, 750],
      ]),
      Título: margin('Título', [
        ['Dune: Parte dos', 2812, 180, 51, 21, 85, 728],
        ['Arcane', 1976, 154, 32, 9, 59, 410],
        ['Flow', 1380, 110, 16, 5, 41, 340],
      ]),
    },
  },
}

const createSeller = commercial.vendedores.panes['Red comercial'].create
createSeller.check = (_, v) => (balance(v.Nombre) ? 'Este nombre ya está en la red comercial.' : '')
createSeller.apply = (r) => {
  sellers.push(r[0])
  createSeller.fields['Depende de'].push(r[0])
}
const settlement = finance.conciliacion.panes.Liquidaciones.create
settlement.apply = (r) => {
  const diff = Number(r[2]) - Number(r[3])
  r[4] = money(diff)
  r[5] = Math.abs(diff) < 0.005 ? 'Conciliado' : 'Discrepancia'
}
