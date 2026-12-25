import { useRef, useState } from 'react'
import type { KeyboardEvent, TouchEvent } from 'react'
import { frames, shown } from './artwork'
import { title, type Item } from './catalog'
import { Icon, Picture } from './ui'

export function MovieGallery({ item, onUnavailable }: { item: Item; onUnavailable: () => void }) {
  const [failed, skip] = useState<string[]>([])
  const [selected, select] = useState('')
  const [loaded, setLoaded] = useState('')
  const [expanded, expand] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const swipe = useRef<[number, number]>([0, 0])
  const photos = frames(item)
    .map((frame) => ({
      ...frame,
      url: failed.includes(frame.url) && frame.backup ? frame.backup : frame.url,
    }))
    .filter((frame) => !failed.includes(frame.url))
  const index = Math.max(
    0,
    photos.findIndex((frame) => frame.url === selected),
  )
  const current = photos[index]
  if (!current) return null
  const url = current.url
  const label = current.type === 'poster' ? 'Imagen destacada' : 'Escena ' + (index + 1)
  function move(step: number) {
    select(photos[(index + step + photos.length) % photos.length].url)
  }
  function failedImage() {
    if (photos.length === 1 && (!current.backup || current.backup === url)) {
      dialog.current?.close()
      onUnavailable()
      return
    }
    select(
      current.backup && current.backup !== url
        ? current.backup
        : photos[(index + 1) % photos.length].url,
    )
    skip((list) => [...list, url])
  }
  function keys(event: KeyboardEvent) {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault()
      move(event.key === 'ArrowLeft' ? -1 : 1)
    }
  }
  function start(event: TouchEvent) {
    swipe.current = [event.touches[0].clientX, event.touches[0].clientY]
  }
  function end(event: TouchEvent) {
    const dx = event.changedTouches[0].clientX - swipe.current[0]
    const dy = event.changedTouches[0].clientY - swipe.current[1]
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) move(dx < 0 ? 1 : -1)
  }
  const name = title(item)
  const controls = photos.length > 1 && (
    <div className="galleryArrows">
      <button className="icon" aria-label="Imagen anterior" onClick={() => move(-1)}>
        <Icon name="caret-left" size={19} />
      </button>
      <span aria-live="polite" aria-atomic="true">
        {index + 1} / {photos.length}
      </span>
      <button className="icon" aria-label="Imagen siguiente" onClick={() => move(1)}>
        <Icon name="caret-right" size={19} />
      </button>
    </div>
  )
  return (
    <section
      className="player movieGallery"
      aria-label={'Imágenes de ' + name}
      onKeyDown={keys}
      onTouchStart={start}
      onTouchEnd={end}
    >
      <button
        className="picture"
        aria-label={'Ampliar imagen de ' + name}
        onClick={() => {
          dialog.current?.showModal()
          expand(true)
        }}
      >
        {loaded !== url && <span className="pictureLoading" aria-hidden />}
        <Picture
          key={url}
          src={url}
          // Solo la primera imagen de cada título tiene copias.
          shape={url === frames(item)[0].url ? 'wide' : undefined}
          original={1920}
          sizes="(min-width: 1024px) 58vw, 100vw"
          alt={label + ' de ' + name}
          fetchPriority="high"
          decoding="async"
          onLoad={(event) => {
            setLoaded(url)
            shown.set(item.contentId, event.currentTarget.currentSrc)
          }}
          onError={failedImage}
        />
        <span className="enlarge">
          <Icon name="corners-out" size={21} />
        </span>
      </button>
      {controls}
      <dialog
        className="lightbox"
        ref={dialog}
        aria-label={'Galería de ' + name}
        onClose={() => expand(false)}
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close()
        }}
      >
        {expanded && <img src={url} alt={label + ' de ' + name} />}
        <button
          className="icon closeGallery"
          aria-label="Cerrar galería"
          onClick={() => dialog.current?.close()}
        >
          <Icon name="x" />
        </button>
        {controls}
      </dialog>
    </section>
  )
}
