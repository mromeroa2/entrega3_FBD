from fastapi import FastAPI, HTTPException, Query, Response, Header
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError
from datetime import datetime, timezone, date, time, timedelta
from zoneinfo import ZoneInfo
from secrets import compare_digest
import os

app = FastAPI()

app.add_middleware( 
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
    expose_headers=["X-Hay-Siguiente"]
)

client = MongoClient(os.environ["MONGO_URI"])
db = client["wheels_alpes"]
class NuevaResenia(BaseModel):
    id_viaje: int = Field(gt=0)
    id_pasajero: int = Field(gt=0)
    id_conductor: int = Field(gt=0)
    nombre_pasajero: str
    calificacion: int = Field(ge=1, le=5)
    comentario: str

@app.get("/pasajeros/{id_pasajero}/resenias/{id_viaje}")
def obtener_resenia(id_pasajero: int, id_viaje: int, x_api_key: str = Header(default="")):
    clave = os.environ["APEX_API_KEY"]

    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    resenia = db["resenias"].find_one(
        {
            "id_pasajero": id_pasajero,
            "id_viaje": id_viaje,
            "estado": {"$in": ["publicada", "destacada"]}
        },
        {"_id": 0, "calificacion": 1, "comentario": 1}
    )

    if resenia is None:
        raise HTTPException(404, "La reseña no está disponible para editar")

    return resenia

@app.get("/conductores/{id_conductor}/resenias")
def consultar_resenias(
    id_conductor: int,
    response: Response,
    orden: str = "fecha",
    pagina: int = Query(default=1, ge=1)
):
    filtro = {
        "id_conductor": id_conductor,
        "estado": {"$in": ["publicada", "destacada"]}
    }

    campos = {
        "_id": 0,
        "nombre_pasajero": 1,
        "fecha_creacion": 1,
        "calificacion": 1,
        "comentario": 1,
        "respuesta": 1
    }

    if orden == "fecha":
        ordenamiento = [("fecha_creacion", -1), ("_id", -1)]
    elif orden == "utilidad":
        ordenamiento = [("calificacion", -1), ("fecha_creacion", -1), ("_id", -1)]
    else:
        raise HTTPException(400, "El orden debe ser fecha o utilidad")

    cantidad = 10
    inicio_pagina = (pagina - 1) * cantidad

    consulta = db["resenias"].find(filtro, campos).sort(ordenamiento)
    resenias = list(consulta.skip(inicio_pagina).limit(cantidad + 1))

    response.headers["X-Hay-Siguiente"] = "si" if len(resenias) > cantidad else "no"
    return resenias[:cantidad]

@app.post("/resenias", status_code=201)
def publicar_resenia(datos: NuevaResenia, x_api_key: str = Header(default="")):
    clave = os.environ["APEX_API_KEY"]

    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    comentario = datos.comentario.strip()
    nombre = datos.nombre_pasajero.strip()

    if not comentario or not nombre:
        raise HTTPException(422, "El comentario y el nombre son obligatorios")

    resenia = {
        "id_viaje": datos.id_viaje,
        "id_pasajero": datos.id_pasajero,
        "id_conductor": datos.id_conductor,
        "nombre_pasajero": nombre,
        "calificacion": datos.calificacion,
        "comentario": comentario,
        "fecha_creacion": datetime.now(timezone.utc),
        "estado": "publicada"
    }

    try:
        db["resenias"].insert_one(resenia)
    except DuplicateKeyError:
        raise HTTPException(409, "Ya publicaste una reseña para este viaje")

    return {"mensaje": "Reseña publicada"}

@app.get("/pasajeros/{id_pasajero}/resenias")
def historial_pasajero(
    id_pasajero: int,
    pagina: int = Query(default=1, ge=1),
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]

    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    campos = {
        "_id": 0,
        "id_viaje": 1,
        "id_conductor": 1,
        "fecha_creacion": 1,
        "calificacion": 1,
        "comentario": 1,
        "estado": 1,
        "respuesta": 1
    }
    resenias = db["resenias"].find({"id_pasajero": id_pasajero}, campos)
    resenias = resenias.sort([("fecha_creacion", -1), ("_id", -1)])
    resultados = list(resenias.skip((pagina - 1) * 10).limit(11))
    return {"resenias": resultados[:10], "hay_siguiente": len(resultados) > 10}

class EdicionResenia(BaseModel):
    calificacion: int = Field(ge=1, le=5)
    comentario: str


@app.put("/pasajeros/{id_pasajero}/resenias/{id_viaje}")
def editar_resenia(
    id_pasajero: int,
    id_viaje: int,
    datos: EdicionResenia,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]

    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    comentario = datos.comentario.strip()
    if not comentario:
        raise HTTPException(422, "El comentario es obligatorio")

    filtro = {
        "id_pasajero": id_pasajero,
        "id_viaje": id_viaje,
        "estado": {"$in": ["publicada", "destacada"]}
    }
    cambios = {
        "calificacion": datos.calificacion,
        "comentario": comentario,
        "fecha_edicion": datetime.now(timezone.utc)
    }

    resultado = db["resenias"].update_one(filtro, {"$set": cambios})

    if resultado.matched_count == 0:
        raise HTTPException(404, "La reseña ya no está disponible para editar")

    return {"mensaje": "Reseña actualizada"}


@app.delete("/pasajeros/{id_pasajero}/resenias/{id_viaje}")
def eliminar_resenia(
    id_pasajero: int,
    id_viaje: int,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]

    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    filtro = {
        "id_pasajero": id_pasajero,
        "id_viaje": id_viaje,
        "estado": {"$in": ["publicada", "destacada"]}
    }
    cambios = {
        "estado": "eliminada",
        "eliminada_por": "pasajero",
        "fecha_eliminacion": datetime.now(timezone.utc)
    }

    resultado = db["resenias"].update_one(filtro, {"$set": cambios})

    if resultado.matched_count == 0:
        raise HTTPException(404, "La reseña no existe o ya fue eliminada")

    return {"mensaje": "Reseña eliminada"}

class NuevaCalificacion(BaseModel):
    id_viaje: int = Field(gt=0)
    id_conductor: int = Field(gt=0)
    id_pasajero: int = Field(gt=0)
    puntuacion: int = Field(ge=1, le=5)
    comentario: str = ""


@app.post("/calificaciones", status_code=201)
def calificar_pasajero(datos: NuevaCalificacion, x_api_key: str = Header(default="")):
    clave = os.environ["APEX_API_KEY"]

    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    calificacion = {
        "id_viaje": datos.id_viaje,
        "id_conductor": datos.id_conductor,
        "id_pasajero": datos.id_pasajero,
        "puntuacion": datos.puntuacion,
        "fecha_creacion": datetime.now(timezone.utc)
    }

    comentario = datos.comentario.strip()
    if comentario:
        calificacion["comentario"] = comentario

    try:
        db["calificaciones"].insert_one(calificacion)
    except DuplicateKeyError:
        raise HTTPException(409, "Ya calificaste a este pasajero en este viaje")

    return {"mensaje": "Calificación guardada"}

@app.get("/pasajeros/{id_pasajero}/calificaciones")
def calificaciones_del_pasajero(id_pasajero: int, pagina: int = Query(default=1, ge=1)):
    campos = {
        "_id": 0,
        "puntuacion": 1,
        "fecha_creacion": 1,
        "comentario": 1
    }

    consulta = db["calificaciones"].find({"id_pasajero": id_pasajero}, campos)
    consulta = consulta.sort([("fecha_creacion", -1), ("_id", -1)])
    resultados = list(consulta.skip((pagina - 1) * 10).limit(11))

    return {"calificaciones": resultados[:10], "hay_siguiente": len(resultados) > 10}

@app.get("/conductores/{id_conductor}/historial")
def historial_conductor(
    id_conductor: int,
    orden: str = "fecha",
    pagina: int = Query(default=1, ge=1),
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    if orden == "fecha":
        criterio = [("fecha_creacion", -1), ("_id", -1)]
    elif orden == "calificacion":
        criterio = [("calificacion", -1), ("fecha_creacion", -1), ("_id", -1)]
    else:
        raise HTTPException(422, "El orden debe ser fecha o calificacion")

    campos = {
        "_id": 0,
        "id_viaje": 1,
        "id_pasajero": 1,
        "nombre_pasajero": 1,
        "fecha_creacion": 1,
        "calificacion": 1,
        "comentario": 1,
        "estado": 1,
        "respuesta": 1
    }

    consulta = db["resenias"].find({"id_conductor": id_conductor}, campos)
    resultados = list(consulta.sort(criterio).skip((pagina - 1) * 10).limit(11))

    return {"resenias": resultados[:10], "hay_siguiente": len(resultados) > 10}

@app.get("/conductores/{id_conductor}/viajes/{id_viaje}/pasajeros/{id_pasajero}/respuesta")
def consultar_respuesta(
    id_conductor: int,
    id_viaje: int,
    id_pasajero: int,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    filtro = {
        "id_conductor": id_conductor,
        "id_viaje": id_viaje,
        "id_pasajero": id_pasajero,
        "estado": {"$in": ["publicada", "destacada"]}
    }

    resenia = db["resenias"].find_one(filtro, {"_id": 0, "respuesta": 1})
    if resenia is None:
        raise HTTPException(404, "La reseña no está disponible para responder")

    respuesta = resenia.get("respuesta") or {}
    return {"texto": respuesta.get("texto", "")}

class RespuestaConductor(BaseModel):
    texto: str


@app.put("/conductores/{id_conductor}/viajes/{id_viaje}/pasajeros/{id_pasajero}/respuesta")
def guardar_respuesta(
    id_conductor: int,
    id_viaje: int,
    id_pasajero: int,
    datos: RespuestaConductor,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    texto = datos.texto.strip()
    if not texto:
        raise HTTPException(422, "Escribe una respuesta")

    filtro = {
        "id_conductor": id_conductor,
        "id_viaje": id_viaje,
        "id_pasajero": id_pasajero,
        "estado": {"$in": ["publicada", "destacada"]}
    }

    respuesta = {
        "texto": {"$literal": texto},
        "fecha_respuesta": {"$ifNull": ["$respuesta.fecha_respuesta", "$$NOW"]},
        "fecha_edicion": {"$cond": ["$respuesta.fecha_respuesta", "$$NOW", None]}
    }

    resultado = db["resenias"].update_one(filtro, [{"$set": {"respuesta": respuesta}}])
    if resultado.matched_count == 0:
        raise HTTPException(404, "La reseña ya no está disponible para responder")

    return {"mensaje": "Respuesta guardada"}


@app.delete("/conductores/{id_conductor}/viajes/{id_viaje}/pasajeros/{id_pasajero}/resenia")
def retirar_resenia(
    id_conductor: int,
    id_viaje: int,
    id_pasajero: int,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    filtro = {
        "id_conductor": id_conductor,
        "id_viaje": id_viaje,
        "id_pasajero": id_pasajero,
        "estado": {"$in": ["publicada", "destacada"]}
    }
    cambios = {
        "estado": "eliminada",
        "eliminada_por": "conductor",
        "fecha_eliminacion": datetime.now(timezone.utc)
    }

    resultado = db["resenias"].update_one(filtro, {"$set": cambios})
    if resultado.matched_count == 0:
        raise HTTPException(404, "La reseña no existe en tu perfil o ya fue retirada")

    return {"mensaje": "Reseña retirada"}


@app.get("/conductores/{id_conductor}/evolucion")
def evolucion_conductor(id_conductor: int, anio: int = Query(ge=1, le=9999)):
    pipeline = [
        {"$match": {
            "id_conductor": id_conductor,
            "estado": {"$in": ["publicada", "destacada"]}
        }},
        {"$set": {
            "mes": {"$dateToString": {
                "format": "%Y-%m",
                "date": "$fecha_creacion",
                "timezone": "America/Bogota"
            }}
        }},
        {"$match": {"mes": {"$gte": f"{anio:04d}-01", "$lte": f"{anio:04d}-12"}}},
        {"$group": {
            "_id": "$mes",
            "promedio": {"$avg": "$calificacion"},
            "total_resenias": {"$sum": 1}
        }},
        {"$sort": {"_id": 1}},
        {"$project": {
            "_id": 0,
            "mes": "$_id",
            "promedio": {"$round": ["$promedio", 2]},
            "total_resenias": 1
        }}
    ]

    return list(db["resenias"].aggregate(pipeline))


@app.get("/pasajeros/{id_pasajero}/reputacion")
def reputacion_pasajero(
    id_pasajero: int,
    desde: date | None = None,
    hasta: date | None = None,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    if desde and hasta and desde > hasta:
        raise HTTPException(422, "La fecha Desde debe ser anterior o igual a Hasta")

    zona = ZoneInfo("America/Bogota")
    filtro = {"id_pasajero": id_pasajero}
    fechas = {}

    if desde:
        fechas["$gte"] = datetime.combine(desde, time.min, tzinfo=zona)
    if hasta and hasta < date.max:
        dia_siguiente = hasta + timedelta(days=1)
        fechas["$lt"] = datetime.combine(dia_siguiente, time.min, tzinfo=zona)
    if fechas:
        filtro["fecha_creacion"] = fechas

    resumen = next(db["resenias"].aggregate([
        {"$match": filtro},
        {"$group": {
            "_id": None,
            "escritas": {"$sum": 1},
            "promedio_otorgado": {"$avg": "$calificacion"},
            "con_respuesta": {"$sum": {"$cond": ["$respuesta.texto", 1, 0]}}
        }}
    ]), {})

    recibido = next(db["calificaciones"].aggregate([
        {"$match": filtro},
        {"$group": {"_id": None, "promedio": {"$avg": "$puntuacion"}}}
    ]), {})

    return {
        "resenias_escritas": resumen.get("escritas", 0),
        "promedio_otorgado": resumen.get("promedio_otorgado"),
        "resenias_con_respuesta": resumen.get("con_respuesta", 0),
        "promedio_recibido": recibido.get("promedio")
    }


def calcular_reputacion_conductor(filtro):
    vigentes = {"estado": {"$in": ["publicada", "destacada"]}}

    pipeline = [
        {"$match": filtro},
        {"$facet": {
            "resumen": [
                {"$group": {
                    "_id": None,
                    "total": {"$sum": 1},
                    "eliminadas": {
                        "$sum": {"$cond": [{"$eq": ["$estado", "eliminada"]}, 1, 0]}
                    },
                    "respondidas": {
                        "$sum": {"$cond": ["$respuesta.texto", 1, 0]}
                    }
                }}
            ],
            "promedio": [
                {"$match": vigentes},
                {"$group": {"_id": None, "valor": {"$avg": "$calificacion"}}}
            ],
            "evolucion": [
                {"$match": vigentes},
                {"$group": {
                    "_id": {"$dateToString": {
                        "format": "%Y-%m",
                        "date": "$fecha_creacion",
                        "timezone": "America/Bogota"
                    }},
                    "promedio": {"$avg": "$calificacion"},
                    "total_resenias": {"$sum": 1}
                }},
                {"$sort": {"_id": 1}},
                {"$project": {
                    "_id": 0,
                    "mes": "$_id",
                    "promedio": {"$round": ["$promedio", 2]},
                    "total_resenias": 1
                }}
            ]
        }}
    ]

    datos = next(db["resenias"].aggregate(pipeline))
    resumen = datos["resumen"][0] if datos["resumen"] else {}
    total = resumen.get("total", 0)
    respondidas = resumen.get("respondidas", 0)

    return {
        "total_recibidas": total,
        "total_eliminadas": resumen.get("eliminadas", 0),
        "porcentaje_respondidas": round(100 * respondidas / total, 2) if total else None,
        "promedio_general": datos["promedio"][0]["valor"] if datos["promedio"] else None,
        "evolucion": datos["evolucion"]
    }

@app.get("/conductores/{id_conductor}/reputacion")
def reputacion_conductor(
    id_conductor: int,
    desde: date | None = None,
    hasta: date | None = None,
    x_api_key: str = Header(default="")
):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    if desde and hasta and desde > hasta:
        raise HTTPException(422, "Desde debe ser anterior o igual a Hasta")

    zona = ZoneInfo("America/Bogota")
    filtro = {"id_conductor": id_conductor}
    fechas = {}

    if desde:
        fechas["$gte"] = datetime.combine(desde, time.min, tzinfo=zona)
    if hasta and hasta < date.max:
        fechas["$lt"] = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=zona)
    if fechas:
        filtro["fecha_creacion"] = fechas

    return calcular_reputacion_conductor(filtro)


@app.get("/reportes/rfc1")
def datos_rfc1(desde: date, hasta: date, x_api_key: str = Header(default="")):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    if desde > hasta or hasta == date.max:
        raise HTTPException(422, "Revisa el período seleccionado")

    zona = ZoneInfo("America/Bogota")
    inicio = datetime.combine(desde, time.min, tzinfo=zona)
    fin = datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=zona)

    pipeline = [
        {"$match": {
            "estado": {"$in": ["publicada", "destacada"]},
            "fecha_creacion": {"$gte": inicio, "$lt": fin}
        }},
        {"$group": {
            "_id": {"viaje": "$id_viaje", "conductor": "$id_conductor"},
            "estrellas": {"$sum": "$calificacion"},
            "resenias": {"$sum": 1}
        }},
        {"$project": {
            "_id": 0,
            "id_viaje": "$_id.viaje",
            "id_conductor": "$_id.conductor",
            "estrellas": 1,
            "resenias": 1
        }}
    ]

    return list(db["resenias"].aggregate(pipeline))


@app.get("/reportes/rfc3")
def datos_rfc3(x_api_key: str = Header(default="")):
    clave = os.environ["APEX_API_KEY"]
    if not x_api_key or not compare_digest(x_api_key.encode(), clave.encode()):
        raise HTTPException(403, "Solicitud no autorizada")

    vigente = {"$in": ["$estado", ["publicada", "destacada"]]}

    pipeline = [
        {"$group": {
            "_id": "$id_conductor",
            "total": {"$sum": 1},
            "respondidas": {"$sum": {"$cond": ["$respuesta.texto", 1, 0]}},
            "vigentes": {"$sum": {"$cond": [vigente, 1, 0]}},
            "estrellas": {"$sum": {"$cond": [vigente, "$calificacion", 0]}}
        }},
        {"$project": {
            "_id": 0,
            "id_conductor": "$_id",
            "total": 1,
            "respondidas": 1,
            "vigentes": 1,
            "estrellas": 1
        }}
    ]

    return list(db["resenias"].aggregate(pipeline))
