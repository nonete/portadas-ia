"""
Portadas IA · avisar a los buscadores
-------------------------------------
Después de publicar la web, avisa con IndexNow (https://www.indexnow.org) de las
páginas que han cambiado en la última lectura. El aviso les llega a Bing y a los
demás buscadores que usan IndexNow. Google no lo usa: lee sitemap.xml por su cuenta.

Lee web/sitio/sitemap.xml, así que hay que ejecutarlo después de web/generar.py.
Solo manda las páginas con fecha de hoy: avisar de páginas que no han cambiado
puede hacer que los buscadores dejen de hacer caso.
"""

import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from generar import CLAVE_INDEXNOW, SITIO, URL_BASE


def main() -> None:
    hoy = datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y-%m-%d")
    sitemap = (SITIO / "sitemap.xml").read_text(encoding="utf-8")
    paginas = [url for url, fecha in re.findall(r"<loc>([^<]+)</loc><lastmod>([^<]+)</lastmod>", sitemap)
               if fecha == hoy and "metodolog" not in url and "methodology" not in url and "methodik" not in url]
    if not paginas:
        print("No hay páginas con fecha de hoy: no se avisa.")
        return
    aviso = json.dumps({"host": URL_BASE.split("//")[1], "key": CLAVE_INDEXNOW,
                        "keyLocation": f"{URL_BASE}/{CLAVE_INDEXNOW}.txt", "urlList": paginas}).encode()
    peticion = urllib.request.Request("https://api.indexnow.org/indexnow", data=aviso,
                                      headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            print(f"IndexNow: {len(paginas)} páginas avisadas (código {respuesta.status}).")
    except (urllib.error.URLError, TimeoutError) as error:
        # La web ya está publicada: un fallo aquí no debe marcar el proceso como fallido.
        print(f"::warning::IndexNow no ha aceptado el aviso: {error}")


if __name__ == "__main__":
    main()
