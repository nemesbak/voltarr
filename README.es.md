<p align="center"><img src="unraid/voltarr.png" width="110" alt="Voltarr"></p>
<h1 align="center">Voltarr</h1>
<p align="center">Monitor de SAI pequeño y bonito. Conecta el SAI por USB y Voltarr lo encuentra solo.</p>
<p align="center"><a href="README.md">English</a></p>

<p align="center"><img src="docs/dashboard-es.png" alt="Voltarr dashboard" width="820"></p>
<p align="center"><img src="docs/mobile.png" alt="Voltarr mobile" width="240"></p>

- **Idiomas**: English, Español, Français, Deutsch, Italiano, Português (según el navegador, con selector arriba); avisos con `NOTIFY_LANG`.
- **Sin configurar nada**: detecta el SAI por USB y escribe la configuración de NUT (APC, Eaton, CyberPower, Riello, Salicru, Phasak, Ablerex… todo lo que soporta NUT).
- **Panel**: batería, flujo red → SAI → servidor, tensión y Hz de entrada/salida, consumo en W, autonomía.
- **Historial propio** (los SAI no guardan nada): 24 h / 7 d / 30 d / 1 año con los cortes marcados.
- **Eventos**: cortes con duración y batería mínima, batería baja, pruebas.
- **Prueba de batería** con botón y automática cada mes; avisa si la batería se desgasta.
- **Avisos** a Telegram y/o webhook (ntfy, Gotify, Home Assistant, n8n…).
- **Servidor NUT en 3493** para que Unraid, Synology, Home Assistant o `upsmon` apaguen con batería baja.

## Instalar
**Unraid**: Apps → busca **Voltarr** o usa la plantilla
`https://raw.githubusercontent.com/nemesbak/voltarr/main/unraid/voltarr.xml`.
Antes desactiva el demonio de SAI de Unraid (Settings → UPS Settings → *Start APC UPS daemon: No*) o el plugin NUT: el USB solo lo puede usar uno.

**Docker**:
```bash
docker run -d --name voltarr --restart unless-stopped --device /dev/bus/usb   -p 8095:8095 -p 3493:3493 -v /ruta/voltarr:/config   -e DEVICE_NAME="Mi servidor" -e NOTIFY_LANG=es -e TZ=Europe/Madrid ghcr.io/nemesbak/voltarr:latest
```
Abre `http://SERVIDOR:8095`. Las opciones están en el [README en inglés](README.md#options-all-optional).

## Apagar el servidor
Un contenedor no puede apagar su equipo: en Unraid usa [`scripts/unraid-shutdown.sh`](scripts/unraid-shutdown.sh) con User Scripts (*At Startup of Array*, en segundo plano); en otros sistemas apunta `upsmon` / Synology / Home Assistant a `ups@SERVIDOR:3493`, usuario `monitor`.

Licencia MIT.
