import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import database as db

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,24}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

app = FastAPI(title="Bulle — Messagerie Mobile", version="1.0.0")


@app.on_event("startup")
def on_startup() -> None:
    db.init_db()


@app.get("/health")
def health_check() -> Dict[str, Any]:
    return {"status": "ok", "database": "postgresql" if db.USE_POSTGRES else "sqlite"}


class ConnectionManager:
    def __init__(self) -> None:
        self.active: Dict[int, Set[WebSocket]] = {}

    async def connect(self, user_id: int, ws: WebSocket) -> bool:
        await ws.accept()
        was_offline = user_id not in self.active or len(self.active[user_id]) == 0
        self.active.setdefault(user_id, set()).add(ws)
        return was_offline

    def disconnect(self, user_id: int, ws: WebSocket) -> bool:
        sockets = self.active.get(user_id)
        if not sockets:
            return False
        sockets.discard(ws)
        if not sockets:
            self.active.pop(user_id, None)
            return True
        return False

    def online_user_ids(self) -> List[int]:
        return list(self.active.keys())

    def is_online(self, user_id: int) -> bool:
        return user_id in self.active and len(self.active[user_id]) > 0

    async def send_to_user(self, user_id: int, payload: Dict[str, Any]) -> None:
        sockets = list(self.active.get(user_id, ()))
        dead: List[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(user_id, ws)

    async def broadcast(self, payload: Dict[str, Any], exclude_user_id: Optional[int] = None) -> None:
        for uid in list(self.active.keys()):
            if exclude_user_id is not None and uid == exclude_user_id:
                continue
            await self.send_to_user(uid, payload)


manager = ConnectionManager()


# --- Pydantic schemas ---

class RegisterRequest(BaseModel):
    username: str
    display_name: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


class UpdateProfileRequest(BaseModel):
    display_name: Optional[str] = None
    bio: Optional[str] = None
    avatar_color: Optional[str] = None


class SendMessageRequest(BaseModel):
    recipient_id: Optional[int] = None
    content: str


# --- Auth dependency ---

def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def get_current_user(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    user = db.get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Session expirée ou invalide.")
    return user


# --- Auth endpoints ---

@app.post("/api/register")
async def register(body: RegisterRequest) -> Dict[str, Any]:
    username = body.username.strip().lower()
    display_name = body.display_name.strip()
    password = body.password

    if not USERNAME_RE.match(username):
        raise HTTPException(
            status_code=400,
            detail="L'identifiant doit contenir 3 à 24 caractères (lettres, chiffres, ., _, -).",
        )
    if len(display_name) < 2 or len(display_name) > 32:
        raise HTTPException(
            status_code=400,
            detail="Le nom affiché doit contenir entre 2 et 32 caractères.",
        )
    if len(password) < 4 or len(password) > 128:
        raise HTTPException(
            status_code=400,
            detail="Le mot de passe doit contenir au moins 4 caractères.",
        )

    try:
        user = db.create_user(username=username, display_name=display_name, password=password)
    except db.DuplicateUsernameError:
        raise HTTPException(status_code=409, detail="Cet identifiant est déjà utilisé.")

    token = db.create_session(user["id"])

    # Notify connected users so the new member appears immediately in their directory
    await manager.broadcast(
        {
            "type": "user_joined",
            "user": {**user, "online": False, "unread_count": 0, "last_message": None},
        },
        exclude_user_id=user["id"],
    )

    return {"token": token, "user": user}


@app.post("/api/login")
def login(body: LoginRequest) -> Dict[str, Any]:
    username = body.username.strip().lower()
    user = db.authenticate_user(username=username, password=body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Identifiant ou mot de passe incorrect.")
    token = db.create_session(user["id"])
    return {"token": token, "user": user}


@app.post("/api/logout")
def logout(authorization: Optional[str] = Header(default=None)) -> Dict[str, bool]:
    token = extract_bearer_token(authorization)
    if token:
        db.delete_session(token)
    return {"ok": True}


@app.get("/api/me")
def get_me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    return {"user": user}


@app.patch("/api/me")
async def update_me(
    body: UpdateProfileRequest,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    display_name = body.display_name.strip() if body.display_name is not None else None
    bio = body.bio.strip() if body.bio is not None else None
    avatar_color = body.avatar_color.strip() if body.avatar_color is not None else None

    if display_name is not None and (len(display_name) < 2 or len(display_name) > 32):
        raise HTTPException(status_code=400, detail="Le nom affiché doit contenir entre 2 et 32 caractères.")
    if bio is not None and len(bio) > 120:
        raise HTTPException(status_code=400, detail="La bio ne doit pas dépasser 120 caractères.")
    if avatar_color is not None and not HEX_COLOR_RE.match(avatar_color):
        raise HTTPException(status_code=400, detail="Couleur invalide.")

    updated = db.update_user_profile(
        user["id"],
        display_name=display_name,
        bio=bio,
        avatar_color=avatar_color,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")

    await manager.broadcast({"type": "user_updated", "user": updated})
    return {"user": updated}


# --- Directory & messages endpoints ---

@app.get("/api/users")
def get_directory(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    data = db.list_directory_for_user(user["id"])
    online_ids = set(manager.online_user_ids())
    for u in data["users"]:
        u["online"] = u["id"] in online_ids
    data["online_count"] = len(online_ids)
    return data


@app.get("/api/messages/general")
def get_general_messages(
    limit: int = Query(default=100, ge=1, le=200),
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    return {"messages": db.get_general_messages(limit=limit)}


@app.get("/api/messages/dm/{other_user_id}")
async def get_dm_messages(
    other_user_id: int,
    limit: int = Query(default=100, ge=1, le=200),
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    other = db.get_user_by_id(other_user_id)
    if not other:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable.")
    read_ids = db.mark_dm_read(reader_id=user["id"], sender_id=other_user_id)
    if read_ids:
        await manager.send_to_user(
            other_user_id,
            {
                "type": "messages_read",
                "reader_id": user["id"],
                "message_ids": read_ids,
            },
        )
    msgs = db.get_dm_messages(user["id"], other_user_id, limit=limit)
    return {"messages": msgs, "other_user": {**other, "online": manager.is_online(other_user_id)}}


@app.post("/api/messages/dm/{other_user_id}/read")
async def mark_read_endpoint(
    other_user_id: int,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    read_ids = db.mark_dm_read(reader_id=user["id"], sender_id=other_user_id)
    if read_ids:
        await manager.send_to_user(
            other_user_id,
            {
                "type": "messages_read",
                "reader_id": user["id"],
                "message_ids": read_ids,
            },
        )
    return {"read_ids": read_ids}


@app.post("/api/messages")
async def post_message_fallback(
    body: SendMessageRequest,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    content = body.content.strip()
    if not content or len(content) > 2000:
        raise HTTPException(status_code=400, detail="Le message doit contenir entre 1 et 2000 caractères.")
    if body.recipient_id is not None:
        if body.recipient_id == user["id"]:
            raise HTTPException(status_code=400, detail="Impossible d'envoyer un message privé à soi-même.")
        if not db.get_user_by_id(body.recipient_id):
            raise HTTPException(status_code=404, detail="Destinataire introuvable.")

    message = db.create_message(sender_id=user["id"], recipient_id=body.recipient_id, content=content)
    payload = {"type": "message", "message": message}
    if body.recipient_id is None:
        await manager.broadcast(payload)
    else:
        await manager.send_to_user(user["id"], payload)
        await manager.send_to_user(body.recipient_id, payload)
    return {"message": message}


# --- Real-time WebSocket ---

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = Query(default="")) -> None:
    user = db.get_user_by_token(token)
    if not user:
        await websocket.close(code=4001)
        return

    user_id = user["id"]
    went_online = await manager.connect(user_id, websocket)
    db.touch_last_seen(user_id)

    await websocket.send_json(
        {
            "type": "connected",
            "user_id": user_id,
            "online_user_ids": manager.online_user_ids(),
        }
    )

    if went_online:
        await manager.broadcast(
            {"type": "presence", "user_id": user_id, "online": True},
            exclude_user_id=user_id,
        )

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue

            event_type = data.get("type")

            if event_type == "ping":
                await websocket.send_json({"type": "pong"})

            elif event_type == "send_message":
                content = str(data.get("content", "")).strip()
                if not content or len(content) > 2000:
                    await websocket.send_json(
                        {"type": "error", "detail": "Message vide ou trop long (2000 caractères max)."}
                    )
                    continue

                raw_recipient = data.get("recipient_id")
                recipient_id: Optional[int] = None
                if raw_recipient is not None:
                    try:
                        recipient_id = int(raw_recipient)
                    except (TypeError, ValueError):
                        continue
                    if recipient_id == user_id or not db.get_user_by_id(recipient_id):
                        await websocket.send_json({"type": "error", "detail": "Destinataire introuvable."})
                        continue

                message = db.create_message(sender_id=user_id, recipient_id=recipient_id, content=content)
                payload = {"type": "message", "message": message}

                if recipient_id is None:
                    await manager.broadcast(payload)
                else:
                    await manager.send_to_user(user_id, payload)
                    await manager.send_to_user(recipient_id, payload)

            elif event_type == "typing":
                is_typing = bool(data.get("is_typing"))
                raw_recipient = data.get("recipient_id")
                typing_payload = {
                    "type": "typing",
                    "sender_id": user_id,
                    "sender_display_name": user["display_name"],
                    "recipient_id": int(raw_recipient) if raw_recipient is not None else None,
                    "is_typing": is_typing,
                }
                if raw_recipient is None:
                    await manager.broadcast(typing_payload, exclude_user_id=user_id)
                else:
                    try:
                        await manager.send_to_user(int(raw_recipient), typing_payload)
                    except (TypeError, ValueError):
                        pass

            elif event_type == "mark_read":
                raw_sender = data.get("sender_id")
                try:
                    sender_id = int(raw_sender)
                except (TypeError, ValueError):
                    continue
                read_ids = db.mark_dm_read(reader_id=user_id, sender_id=sender_id)
                if read_ids:
                    await manager.send_to_user(
                        sender_id,
                        {
                            "type": "messages_read",
                            "reader_id": user_id,
                            "message_ids": read_ids,
                        },
                    )

    except WebSocketDisconnect:
        pass
    finally:
        went_offline = manager.disconnect(user_id, websocket)
        if went_offline:
            last_seen = db.touch_last_seen(user_id)
            await manager.broadcast(
                {
                    "type": "presence",
                    "user_id": user_id,
                    "online": False,
                    "last_seen": last_seen,
                },
                exclude_user_id=user_id,
            )


# --- Static & PWA routes ---

@app.get("/manifest.json")
def serve_manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js")
def serve_sw() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
