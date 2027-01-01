from fastapi import APIRouter, WebSocket

from app.api.request_guards import same_origin, visitor
from app.services.live_call import LiveCall

router = APIRouter()


@router.websocket("/ws/live")
async def live(socket: WebSocket) -> None:
    if not same_origin(socket):
        await socket.close(4003)
        return
    await socket.accept()
    state = socket.app.state
    await LiveCall(socket, visitor(socket), state.limiter, state.usage).run()
