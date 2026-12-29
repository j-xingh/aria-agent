"""Serves the web page. API keys stay here, never in the browser."""
import base64, json, os, uuid

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from livekit import api

import shop, store

load_dotenv()
app = FastAPI()
VOICES = {"simran", "priya", "shreya"}


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/api/orders")
def orders():
    return [{"id": i, "name": o["name"], "phone": o["phone"], "status": shop.status(i)} for i, o in shop.ORDERS.items()]


@app.post("/api/reset")
def reset():
    store.reset_orders()
    return {"ok": True}


@app.get("/api/calls")
def calls():
    return store.list_calls()


@app.get("/api/token")
def token(s: str = "{}"):
    """A temporary pass that lets one browser join one new call."""
    room = f"call-{uuid.uuid4().hex[:8]}"
    settings = {k: str(v) for k, v in json.loads(s).items()}  # manager settings
    jwt = (api.AccessToken()  # reads LIVEKIT_API_KEY and SECRET
           .with_identity("customer")
           .with_attributes(settings)  # Aria has them the moment the caller joins
           .with_grants(api.VideoGrants(room_join=True, room=room, can_update_own_metadata=True))
           .to_jwt())
    return {"url": os.environ["LIVEKIT_URL"], "token": jwt}


@app.get("/api/preview/{voice}")
async def preview(voice: str):
    if voice not in VOICES:
        raise HTTPException(404)
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            "https://api.sarvam.ai/text-to-speech",
            headers={"api-subscription-key": os.environ["SARVAM_API_KEY"]},
            json={"text": "Hi, I am Aria from Aura Skincare.", "target_language_code": "en-IN",
                  "speaker": voice, "model": "bulbul:v3"})
    if r.status_code != 200:
        raise HTTPException(502, "Voice preview failed")
    return Response(base64.b64decode(r.json()["audios"][0]), media_type="audio/wav")