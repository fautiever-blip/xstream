# RECUBA · Referencia de Viewports y Medidas

Archivo de referencia usado como fuente de verdad para todas las medidas del CSS
(`assets/css/tokens.css`, `base.css`, `components.css`). Antes de ajustar cualquier
medida, tamaño de fuente, breakpoint o padding, consulta esta tabla.

## 1. Breakpoints CSS (media queries)

| Token       | Valor   | Dispositivos que cubre                          |
|-------------|---------|-------------------------------------------------|
| `--bp-xs`   | `0`     | Base mobile-first (todo parte de aquí)          |
| `--bp-sm`   | `480px` | Móviles apaisados, foldables estrechos          |
| `--bp-md`   | `768px` | Tablets pequeñas, móviles grandes apaisados     |
| `--bp-lg`   | `1024px`| Tablets apaisadas, laptops pequeñas             |
| `--bp-xl`   | `1280px`| Laptops y desktop estándar                      |
| `--bp-2xl`  | `1536px`| Desktop grande y monitores 1440p+               |

Reglas de uso:
- **Mobile-first**: los estilos base son móvil; las media queries crecen la UI.
- El bottom-nav (navegación tipo app) solo se muestra `< 1024px`.
- El header desktop (nav horizontal completa) solo se muestra `>= 1024px`.
- El drawer móvil se usa `< 1024px`.

## 2. Tabla de dispositivos (viewport físico, CSS px)

| Dispositivo                    | Ancho   | Alto   | DPR | Notas                                   |
|--------------------------------|---------|--------|-----|-----------------------------------------|
| iPhone SE (2ª/3ª gen)          | 375     | 667    | 2   | Mínimo soportado. Probar textos largos.  |
| iPhone 12 / 13 / 14            | 390     | 844    | 3   | Referencia principal móvil.              |
| iPhone 14 Pro Max              | 430     | 932    | 3   | Móvil grande.                           |
| Pixel 7                        | 412     | 915    | 2.6 | Android referencia.                     |
| Galaxy S22                     | 360     | 780    | 3   | Android estrecho.                       |
| Foldable cerrado               | 320     | 700    | 2   | Ancho mínimo absoluto (soportado).      |
| iPad Mini                      | 768     | 1024   | 2   | Punto de salto a `--bp-md`.             |
| iPad Air                       | 820     | 1180   | 2   |                                         |
| iPad Pro 11                    | 834     | 1194   | 2   |                                         |
| iPad Pro 12.9                  | 1024    | 1366   | 2   | Límite móvil/desktop (`--bp-lg`).       |
| Laptop 13"                     | 1366    | 768    | 1   | `--bp-xl` (ajustes por altura).         |
| Desktop 15"                    | 1440    | 900    | 1   | Referencia desktop.                     |
| Desktop 24"                    | 1920    | 1080   | 1   | `--bp-2xl`, container máx. 1200px.      |
| Monitor 27"                    | 2560    | 1440   | 1   | Solo limitar anchos máximos de texto.   |

## 3. Escala tipográfica fluida

Todas las fuentes usan `clamp()` para escalar sin saltos:

| Rol        | clamp()                                                  |
|------------|----------------------------------------------------------|
| Body       | `clamp(0.9375rem, 0.92rem + 0.1vw, 1rem)`  (15→16px)     |
| Small      | `clamp(0.8125rem, 0.8rem + 0.06vw, 0.875rem)`            |
| H1 (hero)  | `clamp(1.75rem, 1.2rem + 2.6vw, 3.25rem)`  (28→52px)     |
| H2         | `clamp(1.375rem, 1.05rem + 1.5vw, 2.25rem)` (22→36px)    |
| H3         | `clamp(1.125rem, 1.02rem + 0.55vw, 1.5rem)`  (18→24px)   |
| Lead       | `clamp(1rem, 0.95rem + 0.25vw, 1.1875rem)` (16→19px)     |

Reglas:
- **Ningún heading puede exceder el ancho**: `overflow-wrap: break-word; hyphens: manual`.
- Títulos con `text-wrap: balance`; párrafos con `text-wrap: pretty`.
- Los textos largos (legales, FAQ) se limitan a `max-width: 72ch`.
- En `<= 360px` se reduce el tracking de los H1/H2 (`letter-spacing: -0.02em`).

## 4. Zona segura (safe areas) y barras de sistema

| Elemento            | Valor                                                        |
|---------------------|--------------------------------------------------------------|
| Notch superior      | `env(safe-area-inset-top)` (≈ 47px en iPhone con notch)      |
| Home indicator      | `env(safe-area-inset-bottom)` (≈ 34px)                       |
| Header sticky       | `padding-top: env(safe-area-inset-top)` + altura 60/72px     |
| Bottom nav          | `padding-bottom: calc(8px + env(safe-area-inset-bottom))`    |
| viewport meta        | `width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover` |

## 5. Reglas anti-zoom (obligatorias, nunca quitar)

1. **Inputs en móvil**: `font-size: 16px` mínimo en `input, select, textarea`.
   Un `font-size < 16px` dispara el zoom automático de iOS Safari al enfocar.
2. **Doble toque**: `touch-action: manipulation` en todos los elementos interactivos
   (botones, links, cards clicables, iconos). Elimina el zoom por doble tap.
3. `maximum-scale=1, user-scalable=no` en el viewport meta (refuerzo).
4. `-webkit-tap-highlight-color: transparent` global.
5. Área táctil mínima de **44×44px** en botones e iconos (accesibilidad WCAG 2.5.8).

## 6. Layout por rango

| Rango         | Grid cards        | Columnas | Notas                                   |
|---------------|-------------------|----------|-----------------------------------------|
| 320–479       | 1 columna         | 1        | Cards apiladas, tablas→lista de cards.  |
| 480–767       | 1–2 columnas      | 1–2      | Hero widget completo, tablas→cards aún. |
| 768–1023      | 2–3 columnas      | 2        | Tablas visibles, bottom-nav oculto.     |
| 1024–1279     | 3 columnas        | 2–3      | Header desktop completo.                |
| 1280+         | 3–4 columnas      | 2–4      | Container 1200px centrado.              |

## 7. Alturas de componentes base (mobile → desktop)

| Componente        | Móvil | Desktop |
|-------------------|-------|---------|
| Header            | 60px  | 72px    |
| Bottom nav        | 64px + safe-area | oculto |
| Hero padding      | 48px  | 112px   |
| Section padding   | 40px  | 88px    |
| Card padding      | 16px  | 20px    |
| Input height      | 48px  | 52px    |
| Botón alto        | 48px  | 48px    |
| Wizard progress   | 48px  | 56px    |

## 8. Rendimiento y assets

- Imágenes: **solo SVG inline** (ilustraciones de marca), sin raster en el UI.
- Fuentes: Google Fonts con `preconnect` + `display=swap`; fallback a system-ui.
- Sin librerías externas: 3 CSS + 4 JS propios, todo cacheable.
- LCP objetivo: hero con texto + ilustración SVG inline (sin requests de imagen).
