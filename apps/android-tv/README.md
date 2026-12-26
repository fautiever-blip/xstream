# Xstream 0.7.1 para Android TV

Cliente nativo en Java con Media3 + OkHttp HTTP/2, decodificación directa HEVC con respaldo automático a H.264, precarga inteligente al enfocar tarjetas (`0401`/`0502`) y reproducción (`/api/v1/tv/preload`), caché en disco de pósters, telemetría `startup_ms`, controles DPAD y Android Keystore. No requiere navegador. El APK de desarrollo se firma con la clave de depuración del entorno Android.

## Compilación

Instala JDK 17 y Android SDK 35, configura `JAVA_HOME` y `ANDROID_HOME` y ejecuta `./gradlew assembleDebug` desde esta carpeta. En Windows ejecuta `gradlew.bat assembleDebug`. Los recursos de marca se leen del directorio hermano `../roku`.

El APK está en `build/outputs/apk/debug`. Instálalo con `adb install -r <archivo.apk>`. La actividad se anuncia en Leanback y en el lanzador general. Para una distribución en tienda hace falta una compilación de publicación firmada por el titular de la aplicación.

## Uso

Se conecta a `https://ogcorps.com`. El catálogo es público. Accede a Mi cuenta desde la cabecera o el botón Menú. Elige Vincular TV y confirma el código desde una cuenta activa en la PWA. La clave se guarda cifrada en el dispositivo.

Elige un perfil al iniciar. Desde el avatar o Menú puedes cambiar de perfil, revisar la bienvenida, comprobar la conexión y abrir las vistas de prueba. Las preferencias se guardan en este televisor. La recuperación con el código 123456, los envíos a soporte, la desconexión por límite de pantallas y los avisos son simulaciones.

En la barra lateral, ↑ y ↓ cambian de sección de catálogo. Derecha entra en el contenido. En la guía, ↑ y ↓ recorren los canales en bucle, OK sintoniza, Derecha abre el reporte y Menú cambia el favorito. Durante un directo, ↑ pasa al canal siguiente y ↓ al anterior. OK abre la guía. Atrás vuelve a la guía sin recorrer los canales vistos.

Play abre el título de la tarjeta. En películas y series, ↓ muestra las opciones de episodio e idioma. Menú también permite reportar un problema. Media3 mantiene los controles de avance y pausa. Consulta la [guía de clientes](../../docs/TV-05.md).

Consulta la [guía del mando, canales y suscripciones de TV 0.6](../../docs/TV-06.md).
