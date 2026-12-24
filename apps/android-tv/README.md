# Xstream 0.7.1 para Android TV

Cliente nativo en Java con Media3 + OkHttp HTTP/2, decodificación directa HEVC con respaldo automático a H.264, precarga inteligente al enfocar tarjetas (`0401`/`0502`) y reproducción (`/api/v1/tv/preload`), caché en disco de pósters, telemetría `startup_ms`, controles DPAD y Android Keystore. No requiere navegador. El APK de desarrollo se firma con la clave de depuración del entorno Android.

## Compilación

Instala JDK 17 y Android SDK 35, configura `JAVA_HOME` y `ANDROID_HOME` y ejecuta `./gradlew assembleDebug` desde esta carpeta. En Windows ejecuta `gradlew.bat assembleDebug`. Los recursos de marca se leen del directorio hermano `../roku`.

El APK está en `build/outputs/apk/debug`. Instálalo con `adb install -r <archivo.apk>`. La actividad se anuncia en Leanback y en el lanzador general. Para una distribución en tienda hace falta una compilación de publicación firmada por el titular de la aplicación.

## Uso

Se conecta a `https://ogcorps.com`. El catálogo es público. Accede a Mi cuenta desde la cabecera o el botón Menú. Elige Vincular TV y confirma el código desde una cuenta activa en la PWA. La clave se guarda cifrada en el dispositivo.

Usa la cruceta, OK y Atrás. Play abre el título de la tarjeta. En vídeo, ↓ o Menú muestran las opciones de episodio y de idioma. Los controles multimedia de Media3 manejan el avance y la pausa. Las preferencias de audio y subtítulos se aplican a pistas disponibles. Las restricciones de catálogo y de servicio figuran en la [guía de clientes](../../docs/TV-05.md).

Consulta la [guía del mando, canales y suscripciones de TV 0.6](../../docs/TV-06.md).
