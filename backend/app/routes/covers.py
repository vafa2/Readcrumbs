"""
GET /portadas/123-M.jpg → la portada 123 de Open Library, servida por nosotros.

La imagen sale de covers.py (memoria, base de datos o, la primera vez,
Open Library). Le decimos al navegador que la guarde un año y que no
vuelva a preguntar ("immutable"): el número de una portada de Open Library
siempre es la misma imagen, así que no hay nada que pueda quedarse viejo.
"""

from fastapi import APIRouter, Request, Response

from .. import covers

router = APIRouter(tags=["portadas"])

FOREVER = "public, max-age=31536000, immutable"


@router.get("/portadas/{name}")
def cover(name: str, request: Request) -> Response:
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

    image = covers.get(cover_id, size)
    if image is None:
        # Sin portada: la página dibuja una con el título (ver portada() en
        # ui.js). no-store para volver a intentarlo la próxima vez, por si
        # Open Library solo estaba caído un momento.
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    return Response(image, media_type="image/jpeg", headers={"ETag": etag, "Cache-Control": FOREVER})
