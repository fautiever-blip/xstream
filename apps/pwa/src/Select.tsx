import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from './ui'

type Props = {
  label: string
  options: Record<string, string>
  value: string
  set: (value: string) => void
  caption?: boolean
  disabled?: boolean
}

export function Select({ label, options, value, set, caption = false, disabled = false }: Props) {
  const id = useId()
  const anchor = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const search = useRef({ text: '', time: 0 })
  const [open, toggle] = useState(false)
  const [active, highlight] = useState(0)
  const entries = Object.entries(options)
  const selected = Math.max(
    0,
    entries.findIndex(([key]) => key === value),
  )
  const blocked = disabled || entries.length < 2
  const expanded = open && !blocked
  const current = entries[selected]?.[1] || 'Sin opciones'

  function show() {
    highlight(selected)
    toggle(true)
  }
  function choose(i: number) {
    const option = entries[i]
    if (option) set(option[0])
    toggle(false)
    anchor.current?.focus({ preventScroll: true })
  }
  useLayoutEffect(() => {
    if (!expanded) return
    const button = anchor.current!,
      list = menu.current!
    const position = () => {
      const rect = button.getBoundingClientRect()
      const mobile = window.innerWidth < 1024
      const bottom =
        (window.visualViewport?.height || window.innerHeight) -
        (mobile ? document.querySelector('.bottom')?.clientHeight || 66 : 0)
      const top = document.querySelector('header')?.clientHeight || 0
      if (rect.bottom < top || rect.top > bottom) {
        toggle(false)
        return
      }
      const below = bottom - rect.bottom - 14,
        above = rect.top - top - 14
      const flip = below < Math.min(300, list.scrollHeight) && above > below
      const width = Math.min(Math.max(210, rect.width), window.innerWidth - 24)
      list.style.width = width + 'px'
      const left = rect.left + width > window.innerWidth - 12 ? rect.right - width : rect.left
      list.style.left = Math.max(12, Math.min(left, window.innerWidth - width - 12)) + 'px'
      list.style.maxHeight = Math.min(320, Math.max(90, flip ? above : below)) + 'px'
      list.style.top = (flip ? rect.top - list.offsetHeight - 6 : rect.bottom + 6) + 'px'
      list.style.transformOrigin = flip ? 'bottom' : 'top'
    }
    function outside(e: Event) {
      if (e.target instanceof Node && !button.contains(e.target) && !list.contains(e.target))
        toggle(false)
    }
    position()
    document.addEventListener('pointerdown', outside, true)
    document.addEventListener('focusin', outside, true)
    window.addEventListener('resize', position)
    window.visualViewport?.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
    return () => {
      document.removeEventListener('pointerdown', outside, true)
      document.removeEventListener('focusin', outside, true)
      window.removeEventListener('resize', position)
      window.visualViewport?.removeEventListener('resize', position)
      window.removeEventListener('scroll', position, true)
    }
  }, [expanded, entries.length])
  useLayoutEffect(() => {
    const list = menu.current
    const row = list?.children[active] as HTMLElement | undefined
    if (!row || !list) return
    if (row.offsetTop < list.scrollTop) list.scrollTop = row.offsetTop
    else if (row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = row.offsetTop + row.offsetHeight - list.clientHeight
  }, [active, expanded])
  function keyboard(e: KeyboardEvent<HTMLButtonElement>) {
    if (e.key === 'Tab') {
      toggle(false)
      return
    }
    if (e.key === 'Escape') {
      if (expanded) {
        e.preventDefault()
        toggle(false)
      }
      return
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      if (expanded) choose(active)
      else show()
      return
    }
    const total = entries.length
    let index = expanded ? active : selected
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (expanded) index = (index + (e.key === 'ArrowDown' ? 1 : -1) + total) % total
    } else if (e.key === 'Home') index = 0
    else if (e.key === 'End') index = total - 1
    else if (e.key.length === 1) {
      const time = Date.now()
      const text =
        (time - search.current.time < 650 ? search.current.text : '') + e.key.toLocaleLowerCase('es')
      search.current = { time, text }
      index = entries.findIndex(([, name]) => name.toLocaleLowerCase('es').startsWith(text))
      if (index < 0) return
    } else return
    e.preventDefault()
    toggle(true)
    highlight(index)
  }
  return (
    <div className="choice">
      {caption && <span className="choiceLabel">{label}</span>}
      <button
        type="button"
        className="choiceTrigger"
        role="combobox"
        aria-haspopup="listbox"
        aria-label={label}
        aria-expanded={expanded}
        aria-controls={expanded ? id : undefined}
        aria-activedescendant={expanded ? id + '-' + active : undefined}
        ref={anchor}
        disabled={blocked}
        onKeyDown={keyboard}
        onClick={() => (expanded ? toggle(false) : show())}
      >
        <span>{current}</span>
        {!blocked && <Icon name="caret-down" size={17} />}
      </button>
      {expanded &&
        createPortal(
          <div ref={menu} role="listbox" aria-label={label} id={id} className="choiceMenu">
            {entries.map(([key, name], i) => (
              <div
                role="option"
                key={key}
                id={id + '-' + i}
                aria-selected={key === value}
                className={active === i ? 'highlight' : ''}
                onMouseMove={() => highlight(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(i)}
              >
                <span>{name}</span>
                {key === value && <Icon name="check" size={18} />}
              </div>
            ))}
          </div>,
          document.body,
        )}
    </div>
  )
}
