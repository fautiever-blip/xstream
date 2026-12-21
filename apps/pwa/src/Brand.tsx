import { Select } from './Select'
import { useState } from 'react'
import { Icon, Logo } from './ui'
import names from './icons.json'
export default function Brand() {
  const [variant, set] = useState('duo')
  return (
    <div className="wrap page brand">
      <h1>Identidad visual</h1>
      <section>
        <Logo />
        <p>Sora · DM Sans · Logotipo en Outfit</p>
        <div className="downloads">
          <a href="/logo.svg" download>
            Logotipo SVG
          </a>
          <a href="/logo-light.svg" download>
            Versión clara
          </a>
          <a href="/symbol.svg" download>
            Símbolo SVG
          </a>
        </div>
      </section>
      <h2>Color</h2>
      <div className="palette">
        {Object.entries({
          Vino: '#93052B',
          Acción: '#D60836',
          Acento: '#FF365D',
          Fondo: '#09090B',
          Superficie: '#19191E',
          Texto: '#FAFAFC',
          Secundario: '#B6B6C1',
          Éxito: '#51DDA7',
          Error: '#FF7485',
          Aviso: '#FFCA62',
          Información: '#7ABEFF',
        }).map(([key, val]) => (
          <div key={key}>
            <div style={{ backgroundColor: val }} />
            {key}
            <small>{val}</small>
          </div>
        ))}
      </div>
      <div className="heading">
        <h2>{names.length} iconos</h2>
        <Select
          label="Estilo"
          value={variant}
          set={set}
          options={{ duo: 'Doble tono', solid: 'Relleno', depth: 'Relieve 3D' }}
        />
      </div>
      <p>Selecciona un icono para descargar el SVG.</p>
      <div className="iconGrid">
        {names.map((name) => (
          <a href={'/icons/' + variant + '/' + name + '.svg'} key={name} download>
            <Icon name={name} sample size={38} variant={variant} />
            {name}
          </a>
        ))}
      </div>
      <p>
        Basados en <a href="/PHOSPHOR-LICENSE.txt">Phosphor Icons · MIT</a>
      </p>
    </div>
  )
}
