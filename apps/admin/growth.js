import {
  icon, cards, scene, detail, label, line, row, split, box, btn, primary, tool, field,
  select, area, switcher, grid, progress, tiles, tabs, save, notice, timeline,
} from './ui.js'

function chart(values, unit) {
  const max = Math.max(...values)
  const points = values.map((v, i) => [12 + i * 100, 188 - v * 166 / max])
  const path = 'M' + points.map(p => p.join(' ')).join(' L')
  return `<div class="chart"><svg viewBox="0 0 624 206" role="img" aria-label="${values.join(', ')} ${unit}">
    <defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="#ff365d" stop-opacity=".44"/><stop offset="100%" stop-color="#ff365d" stop-opacity="0"/></linearGradient></defs>
    ${[22, 77, 132, 188].map(y => `<path d="M12 ${y}h600" stroke="#ffffff20" stroke-dasharray="5 5"/>`).join('')}
    <path d="${path}V188H12Z" fill="url(#fill)"/><path d="${path}" fill="none" stroke="#ff365d" stroke-width="4" stroke-linejoin="round"/>
    ${points.map(([x,y], i) => `<circle cx="${x}" cy="${y}" r="6" fill="#ff365d" stroke="#19191e" stroke-width="3"><title>${values[i]} ${unit}</title></circle>`).join('')}</svg>
    ${line(...['Jun','Jul','Ago','Sep','Oct','Nov','Dic'].map(month => '<span>' + month + '</span>'))}</div>`
}
export function negocio() {
  return tiles([['Ingresos mensuales', '$18.420', 'bank', '+ 8,4 % · USD', 'good'], ['Altas', '214', 'user-plus', 'Diciembre'], ['Bajas', '36', 'user-minus', 'Diciembre'], ['Conversión', '26,8 %', 'chart-line-up', 'De prueba a pago']]) +
    split(box('Ingresos recurrentes', chart([6450, 9870, 9350, 12720, 13910, 16990, 18420], 'USD'), label('Jun – Dic')),
      box('Ingresos por plan', [['Casa', '10.131', 55], ['Premium', '5.526', 30], ['Individual', '2.763', 15]].map(([name, amount, pct]) =>
        progress(name, '$' + amount + ' · ' + pct + ' %', pct)).join('') + row(icon('wallet'), detail('Total mensual', 'Diciembre de 2026'), '<b>$18.420</b>')))
}

function performanceTable(rows) {
  return `<div class="scroll"><table><thead><tr><th>Segmento</th><th>Arranque</th><th>Errores</th><th>Cortes / hora</th></tr></thead><tbody>${rows.map(([name, delay, error, skips]) =>
    `<tr><td>${name}</td><td>${delay} s</td><td>${error} %</td><td>${label(skips, skips > 1 ? 'warn' : 'good')}</td></tr>`).join('')}</tbody></table></div>`
}
export function calidad() {
  return tiles([['Arranque medio', '1,8 s', 'speedometer'], ['Sesiones con error', '0,7 %', 'warning-circle'], ['Cortes por hora', '0,42', 'pause']]) +
    box('Reproducción · Últimas 24 horas', tabs([
      ['Por dispositivo', performanceTable([['Roku', '2,9', '1,8', 1.2], ['Android TV', '1,6', '0,4', 0.3], ['Web', '1,2', '0,2', 0.15]])],
      ['Por país', performanceTable([['México', '1,5', '0,3', 0.22], ['Colombia', '2,8', '1,6', 1.1], ['España', '1,4', '0,3', 0.21]])],
    ])) + box('Errores frecuentes', row(icon('wifi-slash'), detail('Tiempo de espera agotado', 'Roku · Colombia · 12 sesiones'), label('HLS 504', 'warn')) +
      row(icon('video-camera'), detail('Formato de vídeo incompatible', 'Android TV · México · 3 sesiones'), label('DECODER')))
}
export function campanas() {
  return split(box('Nueva campaña', grid(select('Canal', ['Notificación push', 'Correo', 'Aviso en la app'], 'id="channel"'),
    select('Segmento', ['Plan Casa', 'Prueba por vencer', 'Inactivos · 30 días'], 'id="audience"')) +
    field('Título', 'Esta noche en Xstream', 'text', 'id="headline" maxlength="60"') +
    area('Mensaje', 'Vuelve a Hawkins. Ya puedes ver Stranger Things.', 'id="copy" maxlength="180"') +
    grid(select('País', ['Todos', 'México', 'Colombia', 'España']), field('Envío', '2026-12-25T20:00', 'datetime-local')) +
    primary('Programar campaña', 'schedule', 'bell')),
    box('Vista previa', `<div class="push"><img class="landscape" src="${scene(14)}" alt=""><div>
      ${line('<img src="/brand-assets/logo.svg" alt="Xstream">', '<small id="push-channel">Notificación push</small>')}
      <strong id="push-title">Esta noche en Xstream</strong><p id="push-body">Vuelve a Hawkins. Ya puedes ver Stranger Things.</p></div></div>` +
      row(icon('users'), detail('Audiencia', '<span id="target">Plan Casa</span>'))))
}
const versions = [['Roku', '0.7.2', '0.7', 85], ['Android TV', '0.7.1', '0.7', 100], ['Web', '1.2', '1.1', 60]]
export function versiones() {
  return split(box('Versiones de aplicaciones', versions.map(([name, v, min, pct], i) =>
    row(icon(['television-simple', 'monitor-play', 'desktop'][i]), `<div class="grow">${detail(name + ' · v' + v, 'Mínima permitida · v' + min)}${progress('Despliegue', pct + ' %', pct)}</div>`,
      tool('Editar ' + name, 'version:' + i, 'pencil-simple'))).join('')),
    box('Activación gradual', select('Función', ['Saltar introducción', 'Nueva guía EPG', 'Recomendaciones']) + switcher('Activar función') +
      field('Porcentaje de usuarios', 25, 'range', 'min="0" max="100" step="5"') + '<output>25 %</output>' + save('Aplicar distribución')))
}
export function pruebas() {
  return tabs([['Pruebas A/B', box('Portada · Inicio de reproducción',
    `<div class="variants">${[0, 2].map((id, i) => `<div><img class="landscape" src="${scene(id)}" alt="">
      ${line(detail(i ? 'B · Interestelar' : 'A · Dune', '50 % del tráfico'), label(i ? '14,8 %' : '12,2 %', i ? 'good' : ''))}</div>`).join('')}</div>` +
      line('2.400 impresiones · 7 días', btn('Elegir variante', 'winner', 'check')), primary('Nueva prueba', 'test', 'plus'))],
    ['Recomendaciones', split(box('Criterios', select('Señal principal', ['Historial', 'Favoritos', 'Popularidad']) + switcher('Excluir títulos vistos') +
      switcher('Respetar clasificación por edad') + save('Aplicar criterios')),
      box('Porque viste Interestelar', cards([0, 22, 5])),'reverse')]])
}
export function estado() {
  return split(box('Servicios', [['API de catálogo', '42 ms'], ['Autenticación', '31 ms'], ['Origen HLS', '85 ms'], ['Procesador de vídeo', '3 en cola']].map(([name, value]) =>
    row(icon('cube'), detail(name, value), label('Operativo', 'good'))).join('')) +
    box('Red de distribución · CDN', progress('Ciudad de México', '98 % en caché', 98, 'good') + progress('Bogotá', '76 % en caché', 76, 'warn') +
      progress('Madrid', '96 % en caché', 96, 'good')),
    box('Alertas', timeline([['11:35', 'Latencia alta en Bogotá', 'CDN · 312 ms durante 5 minutos'], ['09:12', 'Cola de vídeo normalizada', 'Tiempo de espera inferior a 1 minuto']]),
      label('1 activa', 'warn')) + box('Reglas', field('Latencia máxima (ms)', 250, 'number') + switcher('Avisar por correo') + save()))
}
export function privacidad() {
  return tabs([['Datos personales', box('Solicitudes de privacidad',
    row(icon('download-simple'), detail('Exportación · #DP-024', 'Sofía Torres · Identidad verificada'), btn('Exportar datos', 'export', 'download-simple')) +
    row(icon('trash'), detail('Eliminación · #DP-023', 'Mateo Ruiz · Pendiente de revisión'), btn('Borrar datos', 'erase', 'trash'))) +
    notice('La vista previa no genera archivos ni borra información personal.')],
    ['Derechos de autor', box('Avisos de retirada', row(icon('shield-check'), detail('Aviso #DA-018 · Fotograma promocional', 'Titular pendiente de verificación · 18 dic'), label('En revisión', 'warn'), btn('Revisar', 'review')),
      primary('Registrar aviso', 'claim', 'plus'))]])
}
export function growthDialog(action, id) {
  switch (action) {
    case 'version': return [versions[id][0], grid(field('Versión actual', versions[id][1]), field('Versión mínima', versions[id][2])) +
      switcher('Actualización obligatoria', id === '1') + field('Despliegue (%)', versions[id][3], 'number', 'min="0" max="100"'), 'Aplicar versión']
    case 'schedule': return ['Programar campaña', notice('Se simulará la programación sin enviar notificaciones.'), 'Programar']
    case 'winner': return ['Elegir variante', select('Publicar para todos', ['B · Interestelar', 'A · Dune']), 'Finalizar prueba']
    case 'test': return ['Nueva prueba A/B', field('Nombre', '', 'text', 'required') + select('Métrica', ['Reproducciones', 'Clics', 'Altas']) +
      grid(field('Variante A', 'Original'), field('Variante B', 'Alternativa')), 'Crear prueba']
    case 'export': return ['Exportación · #DP-024', switcher('Datos de cuenta') + switcher('Historial') + select('Formato', ['JSON', 'CSV']), 'Simular exportación']
    case 'erase': return ['Eliminación · #DP-023', notice('Esta simulación conserva todos los datos.') + field('Escribe BORRAR para confirmar', '', 'text', 'required pattern="BORRAR"'), 'Simular borrado']
    case 'claim': return ['Aviso de derechos de autor', field('Titular') + field('Contenido afectado') + area('Motivo y evidencia'), 'Registrar aviso']
    case 'review': return ['Aviso #DA-018', select('Resolución', ['Solicitar evidencia', 'Retirar imagen', 'Cerrar aviso']) + area('Observaciones'), 'Guardar revisión']
  }
}
