from fastapi import APIRouter
from syfu import quarters

from syfu.api.routers import discovery, videos
from syfu.api.routers.agendas import agendas_router
from syfu.api.routers.chat import chat_router
from syfu.api.routers.projects import projects_router
from syfu.api.routers.tasks import tasks_router
from syfu.api.routers.timetable import timetable_router

api_router = APIRouter(prefix='/api')
api_router.include_router(quarters.router)

api_router.include_router(tasks_router)
api_router.include_router(timetable_router)
api_router.include_router(projects_router)
api_router.include_router(agendas_router)
api_router.include_router(chat_router)
api_router.include_router(discovery.router)
api_router.include_router(videos.router)

@api_router.get('/health')
def health():
    return {'status': 'ok'}
