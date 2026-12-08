# Manolo Sin Filtro

Comedia laboral animada en español de España. GitHub Actions prepara un episodio al día con Gemini, genera las voces en Piper, dibuja cada fotograma con Pillow y codifica el vídeo vertical con FFmpeg. El flujo funciona en los servidores de GitHub con tu ordenador apagado.

## Ejecutar en GitHub

1. Abre **Actions → Generar episodio de Manolo**. La programación de `main` está configurada a las 17:17 UTC cada día (18:17 en horario de invierno peninsular y 19:17 en verano). GitHub puede retrasar el inicio.
2. Para probar todo el render con un guion fijo, usa **Run workflow** con **Renderizar el guion fijo con Piper** marcado. Esta prueba funciona sin Gemini y queda identificada como demostración.
3. Para pedir el episodio de producción del día, selecciona `main` y desmarca la prueba. Si ya hay un episodio archivado para esa fecha UTC, el flujo lo registra en el resumen y termina.
4. Abre **Artifacts** en la ejecución y descarga `episodio-…`. Contiene el MP4, guion, metadatos, texto de TikTok, informe de calidad y fotogramas de revisión. Los archivos están disponibles durante siete días. El índice y las huellas de episodios siguen disponibles en la rama privada `manolo-historial`.

La producción necesita `GEMINI_API_KEY`. Si hay que configurarla, crea una clave en un proyecto de [Google AI Studio](https://aistudio.google.com/apikey) sin Cloud Billing y guárdala en **Settings → Secrets and variables → Actions → New repository secret** con ese nombre. `GEMINI_MODEL` es una variable opcional en **Variables**. El generador consulta el catálogo que devuelve la clave y prioriza modelos Flash disponibles documentados en el nivel gratuito.

**Validar cambios de Manolo** ejecuta las pruebas de código sin credenciales ni modelos al modificar el generador. La ejecución diaria guarda el estado en la rama de historial cuando el artefacto validado ya está disponible. Si falla el guardado del estado tras el archivo, se puede reintentar la misma ejecución para recuperar ese artefacto. Los cambios al generador se comprueban sin disparar producción.

## Qué comprueba cada episodio

- Gemini crea una historia con gancho, escalada, giro y remate. El historial compara el título, la premisa, el giro y las líneas relevantes para detectar repeticiones. La detección es heurística.
- Piper sintetiza cada intervención con una voz fija del reparto. El sistema mide la locución y las pausas de cambio de turno. Si el total queda fuera de 90–150 segundos, Gemini revisa el guion con la duración medida, hasta dos revisiones. El vídeo se renderiza una vez que el audio entra en rango.
- El motor 2D articula el cuerpo y el rostro de cada personaje. Las bocas usan los fonemas alineados por Piper y la energía del audio real, con cierre en silencio. El informe JSON registra el resultado de las comprobaciones del guion, las voces, el movimiento, los bocadillos y la decodificación del MP4. Los fotogramas permiten revisar a simple vista la puesta en escena, que requiere criterio humano.
- El MP4 final es 720 × 1280, 24 FPS, H.264 y AAC. Se verifica la decodificación completa, el número de fotogramas y que los tiempos de las pistas cuadren con el WAV y la línea de tiempo al fotograma.

## Publicación en TikTok

Cada episodio aprobado incluye un gancho corto, el aviso de contenido generado con IA y hasta cinco hashtags de la serie y del tema del vídeo. El horario editorial es **20:00 (Europe/Madrid)**. Para la vía de TikTok Studio, descarga `manolo.mp4` y `texto_tiktok.txt`, activa la etiqueta de contenido generado con IA cuando corresponda y selecciona la hora de publicación si la programación está disponible. [TikTok Studio](https://www.tiktok.com/tiktokstudio)

Las reglas de TikTok excluyen de Direct Post las utilidades privadas para las cuentas del propio equipo. El módulo `publicar.py` prepara los archivos de entrega y, si TikTok aprueba una integración con `video.upload`, ofrece el envío oficial de un borrador de un vídeo revisado y autorizado. La confirmación final ocurre en TikTok. Consulta [publicación y autorización](docs/tiktok.md).

## Desarrollo local

Usa Python 3.12 y las herramientas `ffmpeg`, `ffprobe` y la tipografía DejaVu Sans. En Debian o Ubuntu puedes instalarlas con `apt install ffmpeg fonts-dejavu-core`.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m piper_tts.download_voices --download-dir voces es_ES-davefx-medium es_ES-sharvard-medium es_ES-carlfm-x_low es_ES-mls_10246-low es_ES-mls_9972-low
python animar.py --demo --voices voces --output salida
```

Para usar Gemini localmente, proporciónale `GEMINI_API_KEY` mediante el entorno y ejecuta `python animar.py --voices voces --history .estado/historias.json`. El historial de producción se actualiza en GitHub Actions tras guardar el artefacto. `control_calidad.json` también registra la fase y los datos disponibles si se rechaza un episodio.

| Archivo | Función |
| --- | --- |
| `generar.py` | Selección y reintentos de Gemini, esquema narrativo, detección de repeticiones y metadatos |
| `audio.py` | Voces, WAV de referencia y tiempos de diálogo y labios |
| `dibujar.py` | Escenarios, personajes articulados y composición de bocadillos |
| `montar.py` | Codificación y comprobación técnica del MP4 |
| `animar.py` | Flujo completo y control de calidad |
| `historial.py` | Registro de los episodios archivados en GitHub |
| `publicar.py` | Validación del paquete, pie de vídeo y borrador oficial opcional |

## Consumo y referencias

Piper y el renderizado se ejecutan localmente en el runner. Se reutilizan las voces y las dependencias con la caché. El nivel gratuito de GitHub incluye actualmente 500 MB de almacenamiento compartido con Packages, 10 GB de caché por repositorio y crédito mensual de cómputo equivalente a 2.000 minutos de Linux estándar al precio que publica GitHub. Las cuotas se comparten con el resto de usos de la cuenta. Gemini aplica los límites que figuran en AI Studio para el proyecto. El flujo no activa facturación. [GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [Precios de Gemini](https://ai.google.dev/gemini-api/docs/pricing) · [Cuotas de Gemini](https://ai.google.dev/gemini-api/docs/rate-limits)

Las voces de España se descargan del catálogo de Piper. Los modelos MLS usan datos de Multilingual LibriSpeech con licencia CC BY 4.0, y Sharvard usa el corpus de la Universidad de Edimburgo con licencia CC BY 3.0. El título usa Bangers, distribuida con su licencia OFL en `assets/fuentes`. [Modelos de Piper](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES) · [Multilingual LibriSpeech](https://www.openslr.org/94/) · [Sharvard](https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_ES/sharvard/medium/MODEL_CARD)

La dirección visual toma como referencia el ritmo de los planos, los contornos marcados, los bocadillos y las pequeñas reacciones observadas en los vídeos públicos de Triple Estresso. Manolo conserva un reparto, historias y dibujos propios. [Team building](https://www.tiktok.com/@triple.estresso/video/7714753020310981910) · [Me ha tocado mesa](https://www.tiktok.com/@triple.estresso/video/7713648931862826243) · [Diccionario del jefe](https://www.tiktok.com/@triple.estresso/video/7711413404623293718)
