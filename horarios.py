"""
Portadas IA · los horarios de lectura
-------------------------------------
Cada país se lee dos veces al día, a las 8:00 y a las 14:00 DE SU HORA LOCAL.
Este archivo es el único sitio donde se cambian las horas o las zonas horarias:
lo usan actualizar.py, app.py y web/generar.py. (web/worker/index.js lleva una
copia de las zonas, porque es JavaScript: hay que cambiarla también allí.)

Solo usa Python, sin instalar nada. Ejecutado desde GitHub Actions
(python horarios.py) dice si hay algún país pendiente: así, cuando no toca
nada, el proceso termina en segundos y no se gasta Claude.
"""

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HORAS = [8, 14]                 # horas locales de cada país
HORAS_DISCAPACIDAD = [14]       # la sección Discapacidad, una vez al día (hora de Madrid)
MADRID = ZoneInfo("Europe/Madrid")

# En los países con varias zonas horarias se usa la de su prensa principal.
ZONAS = {
    "es": "Europe/Madrid",
    "fr": "Europe/Paris",
    "us": "America/New_York",
    "gb": "Europe/London",
    "de": "Europe/Berlin",
    "it": "Europe/Rome",
    "ru": "Europe/Moscow",
    "cn": "Asia/Shanghai",
    "br": "America/Sao_Paulo",
    "eg": "Africa/Cairo",
}

DATOS = Path(__file__).parent / "datos"


def hora_local(codigo: str, ahora: datetime) -> datetime:
    """La misma hora, vista desde el país."""
    return ahora.astimezone(ZoneInfo(ZONAS[codigo]))


def turno_actual(local: datetime, horas: list = HORAS) -> int | None:
    """La última hora de lectura ya cumplida hoy (8 o 14), o None si aún no toca.

    El reloj puede llegar con retraso, por eso no se exige la hora exacta."""
    cumplidas = [hora for hora in horas if hora <= local.hour]
    return cumplidas[-1] if cumplidas else None


def proxima_lectura(codigo: str, ahora: datetime) -> datetime:
    """Cuándo toca la siguiente lectura de un país, en su hora local."""
    local = hora_local(codigo, ahora)
    for hora in HORAS:
        if hora > local.hour:
            return local.replace(hour=hora, minute=0, second=0, microsecond=0)
    return (local + timedelta(days=1)).replace(hour=HORAS[0], minute=0, second=0, microsecond=0)


def _leer(archivo: Path) -> dict:
    return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}


def pendientes(ahora: datetime) -> list:
    """Los países a los que les falta la lectura de su turno, o alguna traducción de ella."""
    lista = []
    for codigo in ZONAS:
        local = hora_local(codigo, ahora)
        turno = turno_actual(local)
        if turno is None:
            continue
        ultimo = _leer(DATOS / codigo / "ultimo.json")
        hecho = ultimo.get("fecha") == local.strftime("%Y-%m-%d") and ultimo.get("turno") == turno
        origen = [ultimo.get("fecha"), ultimo.get("turno"), ultimo.get("generado")]
        traducciones = list((DATOS / codigo / "traducciones").glob("*/ultimo.json"))
        if not hecho or any(_leer(archivo).get("origen") != origen for archivo in traducciones):
            lista.append(codigo)
    return lista


def discapacidad_pendiente(ahora: datetime) -> bool:
    local = ahora.astimezone(MADRID)
    turno = turno_actual(local, HORAS_DISCAPACIDAD)
    ultimo = _leer(DATOS / "discapacidad" / "ultimo.json")
    return turno is not None and not (
        ultimo.get("fecha") == local.strftime("%Y-%m-%d") and ultimo.get("turno") == turno)


if __name__ == "__main__":
    ahora = datetime.now(MADRID)
    faltan = pendientes(ahora) + (["discapacidad"] if discapacidad_pendiente(ahora) else [])
    print("Pendiente: " + (", ".join(faltan) or "nada"))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as salida:
            salida.write(f"toca={'si' if faltan else 'no'}\n")
