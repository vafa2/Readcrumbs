"""
GET /portadas/123-M.jpg → la portada 123 de Open Library, servida por nosotros.

La imagen sale de covers.py (memoria, base de datos o, la primera vez,
Open Library). Le decimos al navegador que la guarde un año y que no
vuelva a preguntar ("immutable"): el número de una portada de Open Library
siempre es la misma imagen, así que no hay nada que pueda quedarse viejo.

¿Por qué esta ruta es `async def` y las demás no?
FastAPI ejecuta las rutas normales (`def`) en un grupo de hilos que
comparten todas. Descargar una portada de Open Library puede tardar un
par de segundos, y una página puede pedir veinte a la vez: si usaran ese
mismo grupo, lo llenarían y el resto de la web (la API) tendría que
esperar. Por eso:
  - si la portada está en memoria, se contesta al momento, sin hilos;
  - si no, el trabajo lento va a un grupo de hilos PROPIO de las
    portadas (_pool). Las que no caben esperan su turno sin ocupar nada.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Request, Response

from .. import covers

router = APIRouter(tags=["portadas"])

FOREVER = "public, max-age=31536000, immutable"
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="portadas")


@router.get("/portadas/{name}")
async def cover(name: str, request: Request) -> Response:
    match = covers.NAME.match(name)
    if not match:
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    cover_id, size = int(match[1]), match[2]

    # La ETag es una "huella" de la respuesta. Si el navegador ya la tiene
    # y nos la enseña (If-None-Match), contestamos 304 "no ha cambiado"
    # sin enviar la imagen otra vez.
    etag = f'"{cover_id}-{size}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": FOREVER})

    image = covers.from_memory(cover_id, size)
    if image is None:
        # run_in_executor: "hazlo en ese grupo de hilos y avísame cuando
        # acabe". Mientras, el servidor sigue atendiendo otras peticiones.
        image = await asyncio.get_running_loop().run_in_executor(_pool, covers.get, cover_id, size)
    if image is None:
        # Sin portada: en la página se queda la dibujada (ver portada() en
        # ui.js). no-store para volver a intentarlo la próxima vez, por si
        # Open Library solo estaba caído un momento.
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    return Response(image, media_type="image/jpeg", headers={"ETag": etag, "Cache-Control": FOREVER})
