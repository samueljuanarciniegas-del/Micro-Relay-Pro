# Micrófono Relay Pro (versión 0.1)

## Obtener el instalador .EXE
1. En la pestaña **Actions**, espera a que termine **build** y descarga el artefacto **instalador**.

## Uso
1. Instala el programa en las dos PC.
2. En la receptora instala [VB-CABLE](https://vb-audio.com/Cable/) (como administrador) y reinicia.
3. Receptora: **RECIBIR AUDIO** → salida `CABLE Input` → **Activar recepción**.
4. Emisora: **ENVIAR AUDIO** → elige el micrófono, escribe el código de la receptora, **Buscar en la red local** → **Iniciar transmisión**.
5. En Zoom, Discord, OBS, etc., elige como micrófono **CABLE Output**.

Usa audífonos en la receptora si además quieres escuchar, para evitar eco.

## Internet
Opción recomendada: instala Tailscale (tiene plan gratuito) en ambas PC y usa la IP de Tailscale.
Alternativa: redirige el puerto UDP 50555 en el router de la receptora y usa su IP pública.

## Si no conecta
Revisa que el código coincida y que la red de Windows y el firewall permitan el programa.

## Pendiente
UPnP, reducción de ruido, lista de varias PC guardadas y controlador virtual propio.
