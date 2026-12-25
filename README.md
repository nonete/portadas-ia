# 📰 Portadas IA

Web hecha con **Streamlit**, **LangChain** y **Claude** que sigue el día en cinco portadas por país. Arriba hay un selector:

- **España**: El País, El Mundo, ABC, Público y OKdiario.
- **Francia**: Le Monde, Le Figaro, Libération, Le Parisien y Ouest-France.

Todo se muestra en español, también el análisis de la prensa francesa.

Qué muestra:

- **Crispación ahora**: nota de 0 a 100 con Crispito, la mascota, en uno de sus 6 estados.
- **¿Quién quieres que te dé la opinión?**: el día visto por un comunista, un anarquista, un liberal, uno de extrema derecha y una demócrata de centro (personajes inventados, texto de Claude).
- **Lo más repetido hoy**: los temas que comparten las portadas.
- **Periódico a periódico**: resumen, nivel de populismo (0-100) y sesgo de cada uno.
- **Crispación día a día**: una tabla con un registro por día.

## Idiomas de la web

`portadas-ia.com` se puede leer en español, alemán, inglés, portugués, francés, chino y ruso. Arriba de cada página hay un selector de idioma.

- El español está en la raíz (`/`, `/francia/`) y cada idioma en su carpeta (`/en/`, `/en/france/`, `/de/frankreich/`…).
- Los textos fijos (títulos, rótulos, la página de metodología) están traducidos a mano en `web/textos.py`.
- Los textos de la IA (resúmenes, sesgo, crispación y opiniones) se escriben en español y `actualizar.py` los traduce con Claude: una llamada por país e idioma, que se guarda en `datos/<país>/traducciones/<idioma>/`. Solo se traduce lo que falta.
- Si falta la traducción de una lectura, esa página enseña los textos de la IA en español.
- Las páginas fijas por día (`/francia/2026-11-12/`) solo existen en español.

## Sección Discapacidad

Arriba del todo hay un selector de sección: **Portadas** y **Discapacidad** (también `?seccion=discapacidad` en la dirección).

La sección Discapacidad muestra noticias sobre discapacidad de medios españoles, repartidas sin repetirse en **hoy**, **últimas semanas**, **último mes** y **último año**, y un **resumen de la IA** de lo que se está hablando en España.

- `actualizar_discapacidad.py` busca las noticias (Google Noticias, Bing Noticias y el RSS de unos 40 medios), descarta las que no son de prensa española o no van de discapacidad (en los casos dudosos decide Claude), pide el resumen a Claude y guarda `datos/discapacidad/ultimo.json`. Lo ejecuta GitHub Actions después de `actualizar.py`.
- `seccion_discapacidad.py` enseña ese archivo; `app.py` lo llama al elegir la sección.
- Para añadir un medio: una línea en `RSS_PERIODICOS` (o `RSS_ESPECIALIZADOS`) y, si su dirección no acaba en `.es`, `.cat`, `.eus` o `.gal`, otra en `MEDIOS_ES_OTRA_TERMINACION`.

## Cómo funciona

Hay dos piezas:

| Archivo | Qué hace | Quién lo ejecuta |
|---|---|---|
| `actualizar.py` | Lee las portadas, las analiza con Claude y guarda el resultado en `datos/<país>/` | GitHub Actions, a las 8:00 y a las 14:00 de cada país (`horarios.py`) |
| `app.py` | Enseña lo que hay en `datos/<país>/`, según el selector | Streamlit Community Cloud |
| `crear_crispito.py` y `crear_caricaturas.py` | Dibujan la mascota y las caricaturas (carpetas `crispito/` y `caricaturas/`) | Tú, solo si quieres cambiar los dibujos |

En `datos/` hay una carpeta por país (`datos/es`, `datos/fr`) con dos archivos:

- `ultimo.json`: la última actualización (lo que se ve en la web).
- `historial.json`: un registro por día con el nivel de crispación. Cada día se añade uno.

La web no llama a Claude: solo lee esos archivos. Así el consumo es fijo (dos actualizaciones al día por país) y el historial no se pierde.

## Secrets necesarios (en GitHub)

El análisis lo hace **Claude con tu suscripción** (Pro, Max…), a través de Claude Code, el programa oficial de Anthropic. No hace falta clave de API de pago por uso.

1. En tu ordenador, con Claude Code instalado (`npm install -g @anthropic-ai/claude-code`), ejecuta `claude setup-token` y entra con tu cuenta. Te da un token largo que empieza por `sk-ant-oat01-`.
2. En el repositorio → **Settings → Secrets and variables → Actions → New repository secret**, crea:

| Nombre | Valor |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | el token del paso 1 |

3. Opcional, en la pestaña **Variables**: `CLAUDE_MODEL` con el modelo (`sonnet`, `opus`, `haiku`…). Sin ella se usa `sonnet`.

Las lecturas gastan la cuota de tu suscripción (la misma que usas en el chat y en Claude Code). Si algún día no llega, las llamadas fallan y el workflow termina en rojo sin borrar nada. `modelo_claude.py` explica cómo se conecta LangChain con Claude Code. Los Secrets antiguos `OPENAI_API_KEY` y `OPENAI_MODEL` ya no se usan y se pueden borrar.

Streamlit ya no necesita ningún Secret.

## Lanzar una actualización a mano

En el repositorio → pestaña **Actions** → **Actualizar portadas** → **Run workflow**.

## Publicarla en Streamlit Community Cloud

1. Entra en https://share.streamlit.io y pulsa **Create app**.
2. Elige este repositorio, rama `main` y archivo `app.py`.
3. Pulsa **Deploy**.

## Página de configuración (privada)

`https://portadas-ia.com/configuracion` pide una clave (el usuario puede ser cualquiera). No está enlazada desde la web ni aparece en los buscadores. Sirve para:

- **Cambiar los prompts** que recibe Claude. Los originales están en `config/prompts_originales.json`; los cambios se guardan en `config/prompts.json` y `prompts.py` los junta. Si un prompt cambiado no es válido, se usa el original.
- **Lanzar una actualización** de todos los países o de uno solo.

La atiende `web/worker/index.js` (un Worker de Cloudflare). Necesita dos Secrets en GitHub: `CLAVE_CONFIGURACION` (la clave para entrar) y `GITHUB_TOKEN_CONFIG` (un token de GitHub con permiso de lectura y escritura en *Contents* y *Actions* de este repositorio).
