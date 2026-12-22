> Documento histórico. Para las cuentas, los clientes y la instalación actual consulta [Xstream 0.4](../docs/TV-04.md).

# Plan técnico de Xstream

## 1. Cerrar la integración del dominio

1. Comprobar el certificado de origen en 443 y preparar la migración sin cambiar las rutas históricas.
2. Configurar en Cloudflare una regla SSL Full (strict) para `ogcorps.com`. Verificar que el encabezado de origen TLS esté presente mediante el dominio principal y que `/api/v1/runtime` devuelva el mismo origen para cuentas, QR y sesiones.
3. Mantener el HTTPS alternativo como compatibilidad hasta que los clientes en caché se actualicen. La API descubre el origen seguro al arrancar el Roku.

## 2. Validar en el Hisense e iPhone

1. Instalar el ZIP en el instalador del Roku en modo desarrollador.
2. Confirmar Inicio, desplazamiento, regreso a la ficha y foco visible con el mando. Probar la navegación entre Películas, Series y Animados.
3. Escanear el QR, autenticar la cuenta y aprobar el dispositivo desde la PWA. Comprobar caducidad, revocación y la recuperación cuando se pierde conexión.
4. Reproducir una película y un episodio a 720p. Probar pausa, reanudación, pistas que ofrezca la señal y regreso a la ficha. Medir el tiempo al primer fotograma.
5. Probar las dos resoluciones de salida y ajustar líneas de texto, cajas de imagen y zonas seguras a partir de capturas del dispositivo.

## 3. Operación y siguientes funciones

- Medir carga de catálogo y vídeo con varios televisores domésticos. Conservar páginas pequeñas y carátulas bajo demanda.
- Añadir guía de TV en vivo al Roku cuando haya señales autorizadas y filtros de mando por género, reparto y orden. Mantener la misma API paginada.
- Sincronizar favoritos y progreso por cuenta si el uso doméstico lo requiere.
- Conectar GA4 de solo lectura y contrastar sus recuentos con los eventos locales. Mantener las sesiones del proveedor y el catálogo de origen fuera del repositorio.
- Preparar pruebas de despliegue y reversión desde una nueva versión. Mantener los servicios previos disponibles hasta que pasen las comprobaciones del dominio.
