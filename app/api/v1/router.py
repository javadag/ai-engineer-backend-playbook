from fastapi import APIRouter
from app.api.v1.appointments import router as appointments_router
from app.api.v1.doctors import router as doctors_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.patients import router as patients_router
from app.api.v1.chat import router as chat_router

api_router = APIRouter()

api_router.include_router(doctors_router)
api_router.include_router(patients_router)
api_router.include_router(appointments_router)
api_router.include_router(knowledge_router)
api_router.include_router(chat_router)
