// Caché en memoria (stale-while-revalidate) para el catálogo: sirve al instante
// lo ya visto y revalida en background, de modo que «atrás» sea inmediato.
const mem = new Map<string, { data: unknown; at: number }>()
const FRESH_MS = 60_000
const MEM_MAX = 200

export type Cached = {
  /** Espera a la red, como al pulsar Reintentar. La copia guardada solo se usa si falla. */
  fresh?: boolean
  /** Lo que se ha servido es una copia guardada que no se pudo actualizar. */
  onStale?: (error: Error) => void
}

export async function swr<T>(
  key: string,
  signal: AbortSignal,
  loader: () => Promise<T>,
  { fresh, onStale }: Cached = {},
): Promise<T> {
  const hit = mem.get(key)
  if (hit && !fresh && Date.now() - hit.at < FRESH_MS) return hit.data as T
  const request = loader().then((data) => {
    mem.set(key, { data, at: Date.now() })
    if (mem.size > MEM_MAX) {
      const oldest = [...mem.entries()].sort((a, b) => a[1].at - b[1].at)[0]
      if (oldest) mem.delete(oldest[0])
    }
    return data
  })
  if (!hit) return request
  const saved = request.catch((error) => {
    // Cambiar de pantalla cancela la petición: eso no es un fallo del que avisar.
    if (!signal.aborted) onStale?.(error)
    return hit.data as T
  })
  return fresh ? saved : (hit.data as T)
}
