"""
Portadas IA · el modelo de lenguaje: Claude, con tu suscripción

Antes el análisis lo hacía ChatGPT con una clave de OpenAI. Ahora lo hace Claude
a través de Claude Code, el programa oficial de Anthropic para la terminal, que
puede entrar con tu suscripción (Pro, Max…) en lugar de con una clave de pago por
uso. En GitHub Actions se le da un "token" (CLAUDE_CODE_OAUTH_TOKEN) que se crea
una vez con `claude setup-token`.

Este archivo es un pequeño "adaptador": un modelo de LangChain, igual que
ChatOpenAI, pero que por dentro lanza `claude -p` (modo no interactivo). Así el
resto del programa no cambia: sigue siendo  prompt | modelo | resultado.

  - Los mensajes "system" del prompt van como instrucciones de sistema.
  - Los demás mensajes ("human") se envían como la petición.
  - with_structured_output(Clase) usa --json-schema, que obliga a Claude a
    responder con los campos de la clase (igual que antes con ChatGPT).
  - Se desactivan todas las herramientas de Claude Code (--tools ""): solo
    escribe texto, no toca archivos ni ejecuta nada.
"""

import json
import os
import subprocess
import tempfile
import threading
import time
from typing import Any, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, ValidationError

MODELO_POR_DEFECTO = "sonnet"

# Cuántas copias de Claude Code pueden estar trabajando a la vez. Las lecturas
# lanzan varias peticiones en paralelo (.batch); así no se dispara el consumo
# de la suscripción de golpe. Se puede cambiar con la variable CLAUDE_CONCURRENCIA.
_CUPO = threading.BoundedSemaphore(int(os.environ.get("CLAUDE_CONCURRENCIA", "3") or 3))

# Si el error contiene alguna de estas frases no tiene sentido reintentar.
_ERRORES_SIN_REINTENTO = (
    "authentication", "invalid api key", "oauth", "not logged in", "please run /login",
    "credit balance", "subscription", "invalid x-api-key", "401",
)



def _limpiar_token() -> None:
    """Quita espacios, saltos de línea y comillas del token.

    Al copiarlo desde un terminal (sobre todo en el móvil) es fácil que se cuele
    un salto de línea en medio, y entonces Claude lo rechaza. Si aun así no tiene
    la forma esperada, avisa en el registro sin enseñar nada del token.
    """
    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    limpio = "".join(token.split()).strip("\"'")
    if limpio != token:
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = limpio
        print("Aviso: el token de Claude tenía espacios, saltos de línea o comillas; se han quitado.")
    if limpio and not limpio.startswith("sk-ant-oat"):
        print("Aviso: el token de Claude no empieza por 'sk-ant-oat': puede que se haya guardado otro texto.")
    elif limpio and len(limpio) < 100:
        print("Aviso: el token de Claude parece incompleto: es más corto de lo normal.")


_limpiar_token()

# Cuentas, para enseñarlas al final de la lectura.
_USO = {"llamadas": 0, "reintentos": 0, "tokens_entrada": 0, "tokens_salida": 0, "tokens_razonando": 0, "turnos": 0}
_SALIDA_POR_MODELO: dict[str, int] = {}
_BLOQUEO_USO = threading.Lock()


def nombre_del_modelo() -> Optional[str]:
    """Nombre del modelo que se usará, o None si no hay acceso a Claude configurado.

    CLAUDE_MODEL permite elegir otro ("opus", "haiku", un nombre completo…).
    Sin CLAUDE_CODE_OAUTH_TOKEN (el token de la suscripción) se considera que no
    hay acceso: así el programa puede seguir sin IA donde sea opcional.
    """
    if not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip():
        return None
    return os.environ.get("CLAUDE_MODEL", "").strip() or MODELO_POR_DEFECTO


def etiqueta_del_modelo(nombre: str) -> str:
    """Cómo se muestra el modelo en la web: 'sonnet' → 'Claude Sonnet'."""
    nombre = nombre.strip()
    return nombre if nombre.lower().startswith("claude") else f"Claude {nombre.capitalize()}"


def resumen_de_uso() -> str:
    """Una línea con lo que se ha consumido, para el registro del workflow."""
    return (
        f"Claude: {_USO['llamadas']} llamadas ({_USO['reintentos']} reintentos), "
        f"{_USO['tokens_entrada']:,} tokens de entrada y {_USO['tokens_salida']:,} de salida "
        f"({', '.join(f'{modelo}: {salida:,}' for modelo, salida in _SALIDA_POR_MODELO.items()) or 'nada'}; "
        f"razonando: {_USO['tokens_razonando']:,}; turnos: {_USO['turnos']})."
    )


def _quitar_vallas(texto: str) -> str:
    """Quita ```json … ``` por si Claude envuelve así una respuesta JSON."""
    texto = texto.strip()
    if texto.startswith("```"):
        texto = texto.split("\n", 1)[1] if "\n" in texto else ""
        texto = texto.rsplit("```", 1)[0]
    return texto.strip()


def _esquema_sin_referencias(esquema: dict) -> dict:
    """El esquema JSON de pydantic usa $defs/$ref para las clases anidadas.
    Se sustituyen por su contenido para que el esquema sea lo más simple posible."""
    definiciones = esquema.get("$defs", {})

    def resolver(nodo: Any) -> Any:
        if isinstance(nodo, dict):
            if "$ref" in nodo:
                return resolver(definiciones[nodo["$ref"].split("/")[-1]])
            return {clave: resolver(valor) for clave, valor in nodo.items() if clave != "$defs"}
        if isinstance(nodo, list):
            return [resolver(elemento) for elemento in nodo]
        return nodo

    return resolver(esquema)


class ClaudeCode(BaseChatModel):
    """Modelo de chat de LangChain que usa `claude -p` (Claude Code)."""

    model: str = MODELO_POR_DEFECTO
    esquema: Optional[type[BaseModel]] = None  # si se pide salida estructurada
    # Cuánto razona antes de responder: "low", "medium", "high"… Vacío = lo normal del
    # modelo. En los modelos actuales no se puede quitar del todo, solo bajar.
    esfuerzo: str = ""
    reintentos: int = 2
    tiempo_maximo: int = 420  # segundos que se espera a cada respuesta

    @property
    def _llm_type(self) -> str:
        return "claude-code"

    # -- salida estructurada ------------------------------------------------

    def with_structured_output(self, schema: Any, **kwargs: Any):
        """prompt | modelo.with_structured_output(Clase)  →  devuelve un objeto Clase."""
        if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
            raise TypeError("with_structured_output solo admite clases de pydantic (BaseModel).")
        return self.model_copy(update={"esquema": schema}) | PydanticOutputParser(pydantic_object=schema)

    # -- una llamada a Claude Code -------------------------------------------

    def _lanzar(self, sistema: str, peticion: str) -> dict:
        """Ejecuta `claude -p` una vez y devuelve su respuesta JSON."""
        with tempfile.TemporaryDirectory(prefix="claude-") as carpeta:
            archivo_sistema = os.path.join(carpeta, "sistema.txt")
            with open(archivo_sistema, "w", encoding="utf-8") as f:
                f.write(sistema or "Responde de forma clara y precisa.")

            orden = [
                "claude", "-p",
                "--model", self.model,
                "--tools", "",                 # sin herramientas: solo texto
                "--output-format", "json",
                "--no-session-persistence",    # no guarda la conversación
                "--disable-slash-commands",
                "--system-prompt-file", archivo_sistema,
            ]
            if self.esfuerzo:
                orden += ["--effort", self.esfuerzo]
            if self.esquema is not None:
                orden += ["--json-schema", json.dumps(_esquema_sin_referencias(self.esquema.model_json_schema()), ensure_ascii=False)]

            with _CUPO:
                # cwd=carpeta (vacía) para que no lea ningún CLAUDE.md ni ajustes del proyecto.
                proceso = subprocess.run(
                    orden, input=peticion, capture_output=True, text=True,
                    timeout=self.tiempo_maximo, cwd=carpeta,
                )

        salida = (proceso.stdout or "").strip()
        try:
            datos = json.loads(salida)
        except json.JSONDecodeError:
            detalle = (proceso.stderr or salida or "sin respuesta").strip()[:500]
            raise RuntimeError(f"Claude Code no ha devuelto JSON (código {proceso.returncode}): {detalle}")
        if isinstance(datos, list):  # algunas versiones devuelven una lista de eventos
            datos = next((d for d in reversed(datos) if isinstance(d, dict) and d.get("type") == "result"), {})
        if proceso.returncode != 0 or datos.get("is_error"):
            raise RuntimeError(f"Claude Code ha fallado: {str(datos.get('result') or proceso.stderr).strip()[:500]}")
        return datos

    def _texto_de_respuesta(self, datos: dict) -> str:
        """Saca de la respuesta el texto final (o el JSON, si se pidió un esquema)."""
        if self.esquema is None:
            texto = (datos.get("result") or "").strip()
            if not texto:
                raise RuntimeError("Claude ha devuelto una respuesta vacía.")
            return texto

        estructurado = datos.get("structured_output")
        texto = json.dumps(estructurado, ensure_ascii=False) if estructurado else _quitar_vallas(datos.get("result") or "")
        self.esquema.model_validate_json(texto)  # si no cuadra con la clase, falla aquí y se reintenta
        return texto

    # -- interfaz de LangChain ------------------------------------------------

    def _generate(
        self, messages: list[BaseMessage], stop: Optional[list[str]] = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        sistema = "\n\n".join(str(m.content) for m in messages if isinstance(m, SystemMessage))
        peticion = "\n\n".join(str(m.content) for m in messages if not isinstance(m, SystemMessage))

        ultimo_error: Exception | None = None
        for intento in range(self.reintentos + 1):
            try:
                datos = self._lanzar(sistema, peticion)
                texto = self._texto_de_respuesta(datos)
                uso = datos.get("usage") or {}
                with _BLOQUEO_USO:
                    _USO["llamadas"] += 1
                    _USO["tokens_entrada"] += int(uso.get("input_tokens", 0) or 0) + int(uso.get("cache_read_input_tokens", 0) or 0) + int(uso.get("cache_creation_input_tokens", 0) or 0)
                    salida = int(uso.get("output_tokens", 0) or 0)
                    _USO["tokens_salida"] += salida
                    _USO["turnos"] += int(datos.get("num_turns", 0) or 0)
                    _USO["tokens_razonando"] += int((uso.get("output_tokens_details") or {}).get("thinking_tokens", 0) or 0)
                    _SALIDA_POR_MODELO[self.model] = _SALIDA_POR_MODELO.get(self.model, 0) + salida
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content=texto))])
            except (RuntimeError, ValidationError, subprocess.TimeoutExpired, OSError) as error:
                ultimo_error = error
                texto_error = str(error).lower()
                if any(frase in texto_error for frase in _ERRORES_SIN_REINTENTO) or intento == self.reintentos:
                    break
                with _BLOQUEO_USO:
                    _USO["reintentos"] += 1
                time.sleep(20 * (intento + 1))  # 20 s, luego 40 s: por si es un límite de uso pasajero
        raise RuntimeError(str(ultimo_error))
