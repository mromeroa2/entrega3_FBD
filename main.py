from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
from datetime import datetime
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
        ordenamiento = [("utilidad", -1), ("fecha_creacion", -1), ("_id", -1)]
    else:
        raise HTTPException(400, "El orden debe ser fecha o utilidad")

    cantidad = 10
    inicio_pagina = (pagina - 1) * cantidad

    consulta = db["resenias"].find(filtro, campos).sort(ordenamiento)
    resenias = list(consulta.skip(inicio_pagina).limit(cantidad + 1))

    response.headers["X-Hay-Siguiente"] = "si" if len(resenias) > cantidad else "no"
    return resenias[:cantidad]
