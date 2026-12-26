import { list, task, approval, reason, territory, start, end, roles, changes, pending } from './model.js'

const languages = ['es-419', 'es-ES', 'en', 'pt-BR']
const policy = {
  Documento: ['Términos de servicio', 'Política de privacidad', 'Cookies'],
  País: territory,
  Idioma: languages,
  Versión: '',
  Texto: 'textarea:',
  'Solicitar nuevo consentimiento': true,
}
const hold = approval('Aplicar retención legal', 'Congelado', { Expediente: '', Hasta: end })
const drm = {
  Sistema: ['Widevine', 'FairPlay', 'PlayReady'],
  Nivel: ['L1', 'L3'],
  Resolución: ['4K', '1080p', '720p'],
  HDCP: ['2.2', '1.4', 'Desactivado'],
  'Rotación (horas)': 24,
  'Marca de agua forense': true,
}
const rule = {
  Señal: [
    'Huella de dispositivo',
    'BIN virtual',
    'BIN prepago',
    'Registros por IP',
    'Registros por subred',
    'Abuso de prueba QR',
    'Cupón',
  ],
  Umbral: 5,
  'Ventana (min)': 60,
  Puntos: 30,
  Acción: ['Revisar', 'Bloquear', 'Solicitar verificación'],
}
const logs = list('Registro de actividad', 'Fecha|Operador|Acción|Recurso|IP|Motivo|Diferencias JSON', changes, {
  filters: ['Operador', 'Acción', 'Fecha'],
  hide: ['Diferencias JSON'],
  note: 'Historial de la demostración. Abre una fila para comparar los valores anteriores y posteriores.',
})
changes.push([
  '26/12/2026, 08:05',
  'Editorial',
  'Editar ficha',
  'Arcane',
  '192.0.2.40',
  'Corrección de idioma',
  '{"antes":{"idioma":"en"},"después":{"idioma":"es-419"}}',
])
export const governance = {
  'legal-contratos': {
    panes: {
      Documentos: list(
        'Versiones legales',
        'Documento|País|Idioma|Versión|Vigencia|Estado',
        [
          'Términos de servicio|México|es-419|3.2|01 dic|Publicado',
          'Política de privacidad|España|es-ES|2.1|18 nov|Publicado',
          'Cookies|Brasil|pt-BR|1.7|30 dic|Borrador',
        ],
        {
          filters: ['País', 'Idioma'],
          create: task('Nuevo documento', policy, 'Borrador'),
          actions: [
            task(
              'Nueva versión',
              { Versión: '', Texto: 'textarea:', Vigencia: start, 'Pedir nuevo consentimiento': true },
              'Publicado',
            ),
          ],
          related: ['compliance', 'privacidad'],
        },
      ),
      Consentimientos: list(
        'Evidencias de aceptación',
        'Cuenta|Documento|Versión|Fecha UTC|IP|Plataforma|Estado',
        [
          '0842|Términos|3.2|18 dic · 10:35|192.0.2.20|Roku|Aceptado',
          '0843|Privacidad|2.1|20 dic · 09:16|192.0.2.21|PWA|Pendiente',
        ],
        { actions: [task('Solicitar consentimiento', reason, 'Solicitado')] },
      ),
      Contratos: list(
        'Contratos firmados',
        'Referencia|Titular|Territorio|Versión|Estado',
        ['AT-24|Atlas Films|MX|2|Vigente', 'PR-65|Prisma|CO|1|Por vencer'],
        {
          create: task('Registrar contrato', {
            Referencia: '',
            Titular: '',
            Territorio: territory,
            Versión: 1,
            'PDF firmado': 'file:',
            Hasta: end,
          }),
          related: ['licencias', 'royalties'],
        },
      ),
    },
  },
  compliance: {
    panes: {
      Retención: list(
        'Ciclo de vida de los datos',
        'Categoría|Plazo (días)|Tratamiento|Estado',
        [
          'Logs técnicos|30|Purgar|Activo',
          'Historial de visualización|365|Anonimizar|Activo',
          'PII de bajas|30|Eliminar|Activo',
          'Registros fiscales|3650|Conservar|Protegido',
        ],
        {
          actions: [
            {
              ...approval('Modificar política', 'Activo', {
                'Plazo (días)': 90,
                Tratamiento: ['Purgar', 'Conservar', 'Anonimizar'],
              }),
              when: (r) => r[3] !== 'Protegido',
            },
          ],
          related: ['privacidad', 'legal-contratos'],
        },
      ),
      'Retención legal': list(
        'Excepciones a la purga',
        'Recurso|Tipo|Expediente|Hasta|Estado',
        ['0843|Cuenta|LG-19|2027-02-01|Congelado', 'Arcane|Contenido|LG-22|2027-04-30|En revisión'],
        {
          create: task(
            'Abrir expediente',
            { Recurso: '', Tipo: ['Cuenta', 'Contenido'], Expediente: '', Hasta: end, ...reason },
            'En revisión',
          ),
          actions: [hold, approval('Liberar datos', 'Liberado')],
        },
      ),
      Cumplimiento: list(
        'Monitor regional',
        'Marco|Región|Control|Cobertura|Estado',
        [
          'GDPR|UE|Cuota de catálogo local|34 %|Conforme',
          'CCPA|California|Exclusión de venta|100 %|Conforme',
          'LGPD|Brasil|Subtítulos|87 %|Revisar',
          'LFPDPPP|México|Aviso de privacidad|100 %|Conforme',
          'Accesibilidad|UE|Audiodescripción|62 %|Revisar',
        ],
        { actions: [task('Asignar revisión', { Responsable: '', Hasta: end }, 'En revisión')] },
      ),
    },
  },
  geopoliticas: {
    panes: {
      Disponibilidad: list(
        'Matriz territorial',
        'País|Servicio|Catálogo|Canales|Precio|Portabilidad',
        [
          'México|Activo|55.099|1.084|MXN 232|Local',
          'Colombia|Activo|48.032|912|COP 41.650|Local',
          'España|Activo|39.105|762|EUR 11,99|UE',
          'Brasil|Pausado|0|0|BRL 39|Local',
        ],
        {
          filters: ['Servicio'],
          actions: [
            approval('Cambiar cobertura', null, {
              Servicio: ['Activo', 'Pausado'],
              Catálogo: 0,
              Canales: 0,
              Precio: '',
              Portabilidad: ['UE', 'Local', 'Sin restricciones'],
            }),
          ],
          related: ['licencias', 'canales'],
        },
      ),
      'Redes y excepciones': list(
        'Detección de redes',
        'Origen|Territorio|Política|Excepción',
        ['VPN|MX|Verificar|Corporativa', 'Proxy|CO|Bloquear|Ninguna', 'Tor|ES|Bloquear|Ninguna'],
        {
          create: task('Nueva regla', {
            Origen: ['VPN', 'Proxy', 'Tor'],
            Territorio: territory,
            Política: ['Bloquear', 'Verificar', 'Permitir'],
            Excepción: '',
          }),
          actions: [task('Modificar excepción', { Excepción: '', Hasta: end })],
        },
      ),
    },
  },
  'seguridad-soc': {
    metrics: [
      ['Accesos fallidos', '148', 'fingerprint', 'Login y PIN · 15 min'],
      ['Bloqueos', '23', 'lock', 'fail2ban y nftables'],
      ['Alertas WAF', '6', 'shield-check', 'Cloudflare · 2 críticas', 'bad'],
      ['Controles', '11/12', 'seal-check', 'Última revisión · 10:15'],
    ],
    panes: {
      Amenazas: list(
        'Eventos de seguridad',
        'Hora|Señal|Origen|Motor|Intentos|Estado',
        [
          '10:24|Credenciales reutilizadas|192.0.2.10|auth_limits|54|Crítico',
          '10:21|DDoS|AS64500|Cloudflare WAF|842|Bloqueado',
          '10:15|PIN fallido|192.0.2.54|fail2ban|9|Revisar',
          '09:56|Login fallido|192.0.2.16|nftables|15|Bloqueado',
        ],
        {
          filters: ['Estado', 'Motor'],
          actions: [
            approval('Bloquear origen', 'Bloqueado', { Alcance: ['IP', 'ASN', 'País'], Hasta: end }),
            task('Descartar', reason, 'Descartado'),
          ],
          related: ['logs-incidentes', 'antifraude'],
        },
      ),
      Bloqueos: list(
        'Reglas de firewall',
        'Destino|Alcance|Motor|Hasta|Estado',
        ['192.0.2.16|IP|nftables|27 dic|Activo', 'AS64500|ASN|WAF|28 dic|Activo'],
        {
          create: approval('Nuevo bloqueo', 'Activo', {
            Destino: '',
            Alcance: ['IP', 'ASN', 'País'],
            Motor: ['nftables', 'fail2ban', 'WAF'],
            Hasta: end,
          }),
          actions: [approval('Levantar bloqueo', 'Inactivo')],
        },
      ),
      Verificación: list(
        'Historial de hardening · verify-host.sh',
        'Control|Resultado|Hora|Estado',
        ['Acceso SSH|3 / 3|10:15|Conforme', 'Firewall|4 / 4|10:15|Conforme', 'TLS y cabeceras|4 / 5|10:15|Revisar'],
        { actions: [task('Simular verificación', {}, 'En revisión')], chart: [78, 81, 75, 92, 92, 100, 92] },
      ),
    },
  },
  antipirateria: {
    panes: {
      Detecciones: list(
        'Protección de reproducciones',
        'Sesión|Detección|Cuenta|Red|Estado',
        [
          'S-201|Retransmisión|0842|Datacenter|Crítico',
          'S-202|Viaje imposible|0843|VPN|Revisar',
          'S-203|Hogar compartido|0844|Residencial|Revisar',
          'S-204|Extracción de catálogo|0845|Proxy|Bloqueado',
        ],
        {
          filters: ['Detección'],
          actions: [task('Verificar hogar', reason, 'En revisión'), approval('Revocar acceso', 'Bloqueado')],
          related: ['sesiones', 'dispositivos'],
        },
      ),
      DRM: list(
        'Protección por resolución',
        'Sistema|Nivel|Resolución|HDCP|Rotación (horas)',
        ['Widevine|L1|4K|2.2|12', 'FairPlay|L1|1080p|2.2|24', 'PlayReady|L3|720p|1.4|24'],
        { create: task('Nueva política', drm), actions: [approval('Modificar política', null, drm)] },
      ),
      'Marca forense': list(
        'Trazabilidad de filtraciones',
        'Marca|Título|Cuenta|Sesión|Fecha UTC|Estado',
        [
          'WM-962|Dune: Parte dos|0842|S-201|24 dic · 17:20|Detectado',
          'WM-668|Arcane|0844|S-203|21 dic · 15:30|Revisar',
        ],
        { actions: [task('Registrar evidencia', { Referencia: '', Informe: 'file:' }, 'En investigación')] },
      ),
    },
  },
  antifraude: {
    panes: {
      Revisión: list(
        'Cola de riesgo',
        'Caso|Cuenta|Señal|Puntos|Estado',
        [
          'RF-49|0843|Pruebas QR repetidas|94|Crítico',
          'RF-51|0847|BIN prepago|78|Pendiente',
          'RF-53|0846|Cupón duplicado|61|Pendiente',
        ],
        {
          filters: ['Estado'],
          actions: [task('Autorizar', reason, 'Aprobado'), task('Rechazar', reason, 'Rechazado')],
          related: ['atribucion-ventas', 'pagos'],
        },
      ),
      Reglas: list(
        'Puntuación de riesgo',
        'Señal|Umbral|Ventana (min)|Puntos|Acción',
        rule.Señal.map((s, i) => [s, 2 + i, 60, 20 + i * 5, rule.Acción[i % 3]]),
        { create: task('Nueva regla', rule), actions: [task('Ajustar riesgo', rule)] },
      ),
    },
  },
  'secretos-certs': {
    panes: {
      Inventario: list(
        'Certificados y credenciales',
        'Alias|Clase|Permisos|Expira|Estado',
        ['ogcorps.com', 'origin.key', 'Cloudflare', 'GA4', 'Stripe', 'SMTP', 'Webhook BI'].map((s, i) => [
          s,
          ['TLS', 'Origen', 'Token', 'Servicio', 'Pasarela', 'Correo', 'API key'][i],
          ['Edge', 'API → Media', 'Caché', 'Lectura', 'Cobros', 'Envío', 'Lectura'][i],
          i ? '18 mar 2027' : '31 dic 2026',
          i ? 'Vigente' : 'Por vencer',
        ]),
        {
          note: 'Solo se muestran alias y permisos. La rotación se ensaya con referencias ficticias.',
          filters: ['Clase'],
          create: task('Registrar alias', {
            Alias: '',
            Clase: ['API key', 'TLS', 'Token'],
            Permisos: ['Lectura', 'Envío', 'Caché'],
            Expira: end,
          }),
          actions: [
            approval('Rotar credencial', 'Rotada', {
              'Referencia de bóveda': 'vault/demo/next',
              'Validar consumidores': true,
              'Revocar versión anterior': true,
              Expira: end,
            }),
          ],
          related: ['integraciones', 'seguridad-soc'],
        },
      ),
    },
  },
  equipo: {
    panes: {
      'Roles y alcance': list(
        'Matriz de acceso',
        'Rol|Secciones|Alcance',
        Object.entries(roles).map(([role, ids]) => [
          role,
          ids === '*' ? 'Todas' : ids.split(' ').join(', '),
          {
            Vendedor: 'Cartera propia',
            Auditor: 'Lectura temporal',
            Analista: 'Datos anonimizados',
            Soporte: 'Hasta USD 15',
            Editorial: 'Territorio asignado',
            Dirección: 'Lectura ejecutiva',
          }[role] || 'Por departamento',
        ]),
        {
          create: task('Crear rol', {
            Rol: '',
            Secciones: '',
            Alcance: '',
            Ver: true,
            Crear: false,
            Editar: false,
            Eliminar: false,
            Exportar: false,
            Aprobar: false,
            'Ver datos personales': false,
          }),
          actions: [
            approval('Cambiar permisos', null, {
              Recurso: '',
              Alcance: '',
              Ver: true,
              Crear: false,
              Editar: false,
              Eliminar: false,
              Exportar: false,
              Aprobar: false,
              'Ver datos personales': false,
            }),
          ],
        },
      ),
      Personal: list(
        'Identidad del equipo',
        'Empleado|Departamento|Rol|Hasta|Estado',
        [
          'Ana Ruiz|Ventas|Vendedor|2027-12-31|Activo',
          'Luz Vidal|Operaciones|Seguridad|2027-06-30|Activo',
          'Mario Gil|Control|Auditor|2026-12-31|Temporal',
        ],
        {
          avatar: true,
          create: approval('Invitar empleado', 'Invitado', {
            Empleado: '',
            Correo: 'email:',
            Departamento: '',
            Rol: Object.keys(roles),
            Hasta: end,
            'Caducidad del enlace (h)': 48,
          }),
          actions: [task('Suspender y revocar sesiones', reason, 'Suspendido')],
        },
      ),
      'Doble aprobación': list('Solicitudes de autorización', 'Acción|Recurso|Solicitante|Fecha|Estado', pending, {
        reviews: true,
        note: 'Las solicitudes críticas requieren la revisión simulada de un segundo operador.',
      }),
      Auditoría: logs,
      Acceso: list(
        'Dispositivos de confianza',
        'Equipo|Ubicación|IP|Último acceso|Estado',
        ['Safari · macOS|México|192.0.2.41|10:15|Confiable', 'Android|España|192.0.2.29|08:52|Anómalo'],
        {
          actions: [
            task('Revocar equipo', reason, 'Revocado'),
            approval('Política de acceso', null, {
              Rol: Object.keys(roles),
              'Inactividad (min)': 15,
              Red: ['VPN corporativa', 'Lista de IP', 'Cloudflare Access'],
              MFA: ['Passkey', 'TOTP', 'YubiKey'],
            }),
          ],
        },
      ),
    },
  },
  privacidad: {
    panes: {
      'Solicitudes DSAR': list(
        'Plazos y verificación',
        'Solicitud|Cuenta|Marco|Plazo|Estado',
        [
          'DP-024|0842|GDPR|6 días|Verificada',
          'DP-026|0843|CCPA|2 días|Pendiente',
          'DP-027|0844|LGPD|12 días|Verificada',
        ],
        {
          create: task(
            'Nueva solicitud',
            { Cuenta: '', Marco: ['GDPR', 'CCPA', 'LGPD', 'LFPDPPP'], Plazo: 30, Tipo: ['Exportar', 'Borrar'] },
            'Pendiente',
          ),
          actions: [
            task('Verificar identidad', { Evidencia: '' }, 'Verificada'),
            ...[
              task(
                'Preparar paquete cifrado',
                {
                  Cuenta: '0842',
                  Sesiones: true,
                  Pagos: true,
                  Historial: true,
                  Dispositivos: true,
                  Consentimientos: true,
                },
                'Preparada',
              ),
              approval('Anonimizar cuenta', 'Anonimizada', { 'Conservar facturas fiscales': true }),
            ].map((a) => ({ ...a, when: (r) => r[4] === 'Verificada' })),
          ],
          related: ['compliance', 'legal-contratos'],
        },
      ),
      'Derechos DMCA': list(
        'Reclamos y contraavisos',
        'Caso|Activo|Titular|Recepción|Estado',
        ['DM-71|Póster · Flow|Alba TV|23 dic · 10:50|En revisión'],
        {
          create: task(
            'Nuevo reclamo',
            { Caso: '', Activo: '', Titular: '', Recepción: start, Prueba: 'file:' },
            'En revisión',
          ),
          actions: [
            task('Verificar titular', { Referencia: '' }, 'Verificado'),
            approval('Retirar activo', 'Retirado'),
            task('Notificar contraaviso', { Referencia: '', Fecha: start }, 'Notificado'),
          ],
        },
      ),
    },
  },
}
