# Perfiles de pantalla Apple — AfterBio

**Consultado:** 25-11-2026. **Estado:** catálogo inicial por perfil de resolución; se añadieron perfiles CSS/DPR externos; validar en navegador real.

Resoluciones físicas en orientación vertical. Los nombres agrupados indican equipos que comparten esa resolución de panel; cada aparato probado debe conservar su propia fila en el registro de pruebas de [`DEVICE-MATRIX.md`](DEVICE-MATRIX.md). Diferencias de escala, navegador, zoom o ventana no quedan cubiertas solo por compartir panel.

## iPhone

| Modelos / perfil | Resolución física (px) | Viewport CSS / DPR | Fuente de especificación |
|---|---:|---|---|
| iPhone 6 | 750 × 1334 | Pendiente / pendiente | [Apple: iPhone 6](https://support.apple.com/en-ie/111954) |
| iPhone 6 Plus / 6s Plus / 7 Plus / 8 Plus | 1080 × 1920 (resolución nativa declarada; el 6 Plus también se comercializó con resolución de renderizado distinta) | Pendiente / pendiente | [Apple: 6s Plus](https://support.apple.com/en-gb/111996), [8 Plus](https://support.apple.com/en-us/111950) |
| iPhone X | 1125 × 2436 | Pendiente / pendiente | [Apple: iPhone X](https://support.apple.com/en-bn/111864) |
| iPhone 11 | 828 × 1792 | Pendiente / pendiente | [Apple: iPhone 11](https://support.apple.com/en-us/111865) |
| iPhone 11 Pro Max | 1242 × 2688 | Pendiente / pendiente | [Apple: iPhone 11 Pro Max](https://support.apple.com/en-us/111878) |
| iPhone 12 mini / 13 mini | 1080 × 2340 | Pendiente / pendiente | [Apple: 12 mini](https://support.apple.com/en-us/111877), [13 mini](https://support.apple.com/es-lamr/111873) |
| iPhone 12 Pro Max | 1284 × 2778 | Pendiente / pendiente | [Apple: iPhone 12 Pro Max](https://support.apple.com/en-us/111874) |
| iPhone 13 Pro Max | 1284 × 2778 | Pendiente / pendiente | [Apple: iPhone 13 Pro Max](https://support.apple.com/en-us/111870) |
| iPhone 14 Pro | 1179 × 2556 | Pendiente / pendiente | [Apple: iPhone 14 Pro](https://support.apple.com/en-us/111849) |
| iPhone 15 Pro Max | 1290 × 2796 | Pendiente / pendiente | [Apple: iPhone 15 Pro Max](https://support.apple.com/en-us/111828) |
| iPhone 16 | 1179 × 2556 | Pendiente / pendiente | [Apple: iPhone 16](https://support.apple.com/en-us/121029) |
| iPhone 16 Pro Max / 17 Pro Max / 18 Pro Max | 1320 × 2868 | Pendiente / pendiente | [Apple: 16 Pro Max](https://support.apple.com/en-us/121032), [17 Pro Max](https://support.apple.com/en-us/125091), [18 Pro Max](https://support.apple.com/es-la/148591) |
| iPhone 17 / 17 Pro / 18 Pro | 1206 × 2622 | Pendiente / pendiente | [Apple: iPhone 17](https://support.apple.com/en-us/125089), [17 Pro](https://support.apple.com/en-us/125090), [18 Pro](https://www.apple.com/iphone-18-pro/specs/) |

Esta tabla ya separa varios tamaños de panel, pero **no enumera todos los SKU de iPhone entre generaciones**. Las resoluciones repetidas y las variantes Plus/Pro/Max deben comprobarse en sus fichas oficiales individuales al incorporarlas al inventario completo.

## iPad

| Perfil / modelo confirmado | Resolución física (px) | Viewport CSS / DPR | Fuente |
|---|---:|---|---|
| iPad (A16, 2025) | 1640 × 2360 | Pendiente / pendiente | [Apple: iPad A16](https://support.apple.com/en-us/122240) |
| Otros iPad mini, Air y Pro | Pendiente de inventario modelo por modelo | Pendiente / pendiente | [Apple: catálogo iPad](https://www.apple.com/ipad/compare/) |

## Registro de medición

En Safari iOS, obtener el viewport CSS y DPR desde una prueba en el navegador del dispositivo. En simulador, identificar expresamente simulador, modelo, versión de iOS, configuración de pantalla/zoom y orientación. Medir iPad también en los modos de ventana que use el producto. No calcular CSS px con `píxeles del panel ÷ DPR` como sustituto de la medición real.

## Perfiles CSS/DPR publicados en internet (referencia externa)

Consultado 25-11-2026 en [Mobile FIRST Apple](https://www.webmobilefirst.com/devices/brands/apple/). Sus datos son perfiles de referencia, no medición Safari hecha para este proyecto. Apple dispone además de una tabla oficial de resolución nativa, puntos UIKit y escalas para modelos antiguos: [Apple Developer Displays](https://developer.apple.com/library/archive/documentation/DeviceInformation/Reference/iOSDeviceCompatibility/Displays/Displays.html). La fuente externa tiene discrepancias de panel en algunos modelos recientes; conservar para panel la ficha oficial Apple.

| Modelo | Año | Viewport CSS vertical | DPR |
|---|---:|---:|---:|
| iPhone 18 Pro / Pro Max | 2026 | 402 × 873 / 440 × 956 | 3 / 3 |
| iPhone 17 / 17 Pro / 17 Pro Max / Air | 2025 | 402 × 874 / 402 × 873 / 440 × 956 / 420 × 912 | 3 |
| iPhone 16 / 16 Plus / 16 Pro Max | 2024 | 393 × 852 / 430 × 932 / 440 × 956 | 3 |
| iPhone 15 / 15 Plus / 15 Pro / 15 Pro Max | 2023 | 393 × 852 / 430 × 932 / 393 × 852 / 430 × 932 | 3 |
| iPhone 14 / 14 Plus / 14 Pro / 14 Pro Max | 2022 | 390 × 844 / 428 × 926 / 390 × 844 / 428 × 928 | 3 |
| iPhone 13 / mini / Pro / Pro Max | 2021 | 390 × 844 / 375 × 812 / 390 × 844 / 428 × 926 | 3 |
| iPhone 12 / mini / Pro / Pro Max | 2020 | 390 × 844 / 360 × 780 / 390 × 844 / 428 × 926 | 3 |
| iPhone SE (2020) | 2020 | 375 × 667 | 2 |
| iPhone 11 / 11 Pro / 11 Pro Max | 2019 | 414 × 896 / 375 × 812 / 414 × 896 | 2 / 3 / 3 |
| iPhone XR / XS Max | 2018 | 414 × 896 / 414 × 896 | 2 / 3 |
| iPhone 8 / 8 Plus / X | 2017 | 375 × 667 / 414 × 736 / 375 × 812 | 2 / 3 / 3 |
| iPhone 7 / 7 Plus / SE (2016) | 2016 | 375 × 667 / 414 × 736 / 320 × 568 | 2 / 3 / 2 |
| iPhone 6s / 6s Plus / 6 | 2015 / 2014 | 375 × 667 / 414 × 736 / 375 × 667 | 2 / 3 / 2 |
| iPad A16 / mini 6 / Air 4 / Pro 11 (2018) | 2025 / 2021 / 2020 / 2018 | 820 × 1180 / 768 × 1024 / 820 × 1180 / 834 × 1194 | 2 |
