# Publicar Manolo Sin Filtro en TikTok

## Publicación desde TikTok Studio

GitHub Actions prepara el vídeo y el texto de cada episodio de producción aprobado, aunque tu ordenador esté apagado. Para publicar sin pagar por otro servicio, descarga el artefacto del episodio y súbelo a TikTok Studio. [TikTok Studio](https://www.tiktok.com/creator-academy/en/article/tiktok-studio)

1. Reproduce `manolo.mp4` y abre `texto_tiktok.txt`. Comprueba la cuenta, el vídeo completo, la descripción y los hashtags antes de enviar el contenido.
2. Sube el archivo desde TikTok Studio. Pega el texto y activa la etiqueta de contenido generado con IA en las opciones de la publicación. El texto generado también incluye la nota de IA. [Contenido generado con IA](https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content)
3. Publica el episodio o usa **Programar** cuando tu cuenta ofrezca esa opción. Puedes preparar varios episodios en una sesión. TikTok documenta programación de 15 minutos a 10 días en la web para las cuentas compatibles. [Programador de vídeos](https://www.tiktok.com/business/en/blog/introducing-video-scheduler-now-you-can-plan-tiktoks-in-advance)

`publicacion.json` identifica el episodio, describe el estado pendiente de revisión y contiene la huella SHA-256 del MP4. GitHub Actions crea este paquete con `python publicar.py prepare --episode-dir salida`. El comando comprueba el informe de calidad, el identificador de los metadatos y la huella real del vídeo. Rechaza demos, vídeos modificados y episodios suspendidos en los controles. Puedes editar el texto en TikTok Studio antes de publicar.

## API oficial y sus requisitos

TikTok excluye de Direct Post las herramientas internas que solo suben contenido a cuentas propias o del equipo. El flujo requiere además que el usuario revise cada publicación, elija su visibilidad y consienta expresamente el envío. Los clientes sin auditar quedan limitados a `SELF_ONLY` y a cuentas privadas. Por ello, la publicación pública automática de este proyecto queda fuera de lo que permite Direct Post. [Normas de publicación](https://developers.tiktok.com/docs/en/content-sharing-guidelines) · [Referencia de Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post)

La opción oficial de **subir un borrador** existe con el permiso `video.upload`. TikTok debe aprobar la aplicación y ese permiso. El titular de la cuenta debe autorizarla mediante OAuth. La API envía el vídeo a la bandeja de TikTok y el titular abre la notificación para revisarlo y completar la publicación en TikTok. La capacidad de obtener esta aprobación para el proyecto depende de TikTok. [Flujo de borradores](https://developers.tiktok.com/docs/en/content-posting-api-get-started-upload-content)

### Configurar una aplicación aprobada para subir borradores

1. En [TikTok for Developers](https://developers.tiktok.com/), registra una aplicación y habilita **Login Kit** y **Content Posting API**. Configura la URL HTTPS de redirección de tu aplicación y solicita el alcance `video.upload` siguiendo el proceso de revisión. [Guía de Login Kit](https://developers.tiktok.com/docs/en/login-kit-web) · [Requisitos de Upload](https://developers.tiktok.com/docs/en/content-posting-api-get-started-upload-content)
2. Una vez aprobada, abre el flujo de autorización OAuth de la aplicación con la cuenta de Manolo Sin Filtro y acepta `video.upload`. La aplicación debe intercambiar el código de autorización por el token desde su servidor, comprobar `state` y mantener privado el secreto de cliente y el token de renovación. Usa el token de acceso concedido para esa cuenta. [Gestión de tokens OAuth](https://developers.tiktok.com/docs/en/login-kit-manage-user-access-tokens)
3. En una terminal privada, introduce el token de acceso temporal sin incluirlo en el historial, por ejemplo con Bash `read -rs -p 'Token de TikTok: ' TIKTOK_ACCESS_TOKEN; export TIKTOK_ACCESS_TOKEN`. El proceso de GitHub Actions entrega el paquete sin secretos de TikTok. Guarda el registro del siguiente paso en una ubicación privada, persistente y exclusiva para esta cuenta.
4. Después de ver el vídeo, autoriza ese archivo concreto con su huella de `publicacion.json`. Sustituye `HUELLA_REVISADA` y la ruta del registro por tus valores.

   ```sh
   python publicar.py draft --episode-dir salida \
     --confirmar-sha256 HUELLA_REVISADA \
     --ledger-dir /ruta/privada/registro-manolo
   ```

5. Consulta el estado con el mismo token y registro. `SEND_TO_USER_INBOX` indica que la notificación está en TikTok. Abre esa notificación, añade el texto y selecciona la etiqueta de IA en el editor. Revisa los ajustes y confirma la publicación en TikTok. [Estados de publicación](https://developers.tiktok.com/docs/en/content-posting-api-reference-get-video-status)

   ```sh
   python publicar.py status --sha256 HUELLA_REVISADA \
     --ledger-dir /ruta/privada/registro-manolo
   unset TIKTOK_ACCESS_TOKEN
   ```

Conserva `borradores.sqlite3` en el directorio de registro para que los reintentos o distintas descargas del mismo episodio usen el mismo estado. El registro bloquea un segundo envío con el mismo identificador de episodio o huella, incluso cuando una petición pudo llegar a TikTok y su respuesta se perdió. Si el estado queda como `inicio_pendiente`, revisa la bandeja de TikTok y resuelve el intento anterior antes de enviar otra copia. Las cargas hechas manualmente desde TikTok Studio se comprueban en la cuenta y en su lista de publicaciones programadas.
