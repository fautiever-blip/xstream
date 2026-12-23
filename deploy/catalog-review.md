# Revisión del catálogo de Xstream

`catalog_review.py` consulta la primera página de películas y la primera de series mediante la integración de catálogo que ya utiliza el servidor de origen. Lee SQLite en modo de solo lectura y genera un informe HTML privado. Si falla una petición o falta una página, termina con error y conserva el último informe. La revisión no descarga vídeos, actualiza fichas ni elimina títulos.

## Ejecución en el VPS

El comando utiliza el entorno Python del origen, que incluye `app.resolver`. El directorio del informe debe existir y tener permisos privados.

```sh
cd /opt/xstream
PYTHONPATH=/opt/xstream venv/bin/python /opt/xstream-platform/tools/catalog_review.py --output /var/lib/xstream-platform/catalog-review/ultimas.html
```

Para repetir una comparación con respuestas guardadas, añade `--source-dir DIRECTORIO --scope "Descripción de la muestra"`. Cada JSON del directorio debe contener un objeto `items` indexado por identificador. Cada ficha lleva `name`, `programType`, `releaseTime`, `updateCount` y `updateTime`. Las respuestas repetidas se consolidan por identificador y fecha.

## Programación opcional

Ejemplo de crontab de usuario para revisar cada seis horas, en la hora local del servidor, con bloqueo para evitar ejecuciones simultáneas. Se debe verificar la disponibilidad y los límites de la fuente antes de habilitarlo.

```cron
17 */6 * * * cd /opt/xstream && PYTHONPATH=/opt/xstream /usr/bin/flock -n /var/lib/xstream-platform/catalog-review/check.lock /opt/xstream/venv/bin/python /opt/xstream-platform/tools/catalog_review.py --output /var/lib/xstream-platform/catalog-review/ultimas.html
```

## Interpretación

Cada ejecución compara con el catálogo publicado. Las novedades pendientes pueden aparecer en varios informes. El muestreo de 500 fichas por categoría no garantiza detectar todas las altas. Para una conciliación completa se requiere una exportación íntegra o un listado paginado estable del proveedor. No se deben inferir bajas de una página incompleta.

Los cambios de episodios se calculan sobre `updateCount` del mismo identificador de temporada. El informe separa los identificadores nuevos cuyo nombre normalizado, tipo y año coinciden con una ficha anterior. Las coincidencias requieren revisión editorial.
