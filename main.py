import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List
from google import genai

# ---- إعداد العميل ----
api_key = "AIzaSyCRG9cQhFmJ_XOOf1Qgic3h_BwOoMdZpVM"
if not api_key:
    raise RuntimeError("GEMINI_API_KEY is not set. Run: setx GEMINI_API_KEY 'your_key_here'")

client = genai.Client(api_key=api_key)

# ---- إنشاء التطبيق ----
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- النماذج ----
class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: List[ChatMessage]

class ChatResponse(BaseModel):
    reply: str

class ImageRequest(BaseModel):
    prompt: str

class ImageResponse(BaseModel):
    image_base64: str

# ---- نقطة المحادثة ----
@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    try:
        text = "\n".join(f"{m.role}: {m.content}" for m in req.messages)
        response = client.models.generate_content(
            model="gemini-2.0-flash-lite-preview",
            contents=text
        )
        return ChatResponse(reply=response.text)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ---- نقطة إنشاء الصور ----
import requests
import base64

import requests, base64
from fastapi import HTTPException

import requests, base64
from fastapi import HTTPException

from huggingface_hub import InferenceClient
import base64, io
from fastapi import HTTPException

from huggingface_hub import InferenceClient
import base64, io
from fastapi import HTTPException

@app.post("/api/image", response_model=ImageResponse)
def generate_image(req: ImageRequest):
    """
    Generate image using BriaAI FIBO (requires HF_TOKEN).
    """
    try:
        hf_token = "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"
        if not hf_token:
            raise HTTPException(status_code=500, detail="HF_TOKEN not set. Run: setx HF_TOKEN your_token_here")

        print(f"🔑 Using HF token: {hf_token[:10]}...")

        client = InferenceClient(
            provider="auto",
            api_key=hf_token
        )

        print(f"🎨 Generating image for prompt: {req.prompt}")
        image = client.text_to_image(req.prompt, model="briaai/FIBO")

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        img_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

        return ImageResponse(image_base64=img_b64)

    except Exception as e:
        print("❌ ERROR:", str(e))
        raise HTTPException(status_code=500, detail=str(e))

# ---- واجهة الويب ----
app.mount("/", StaticFiles(directory="static", html=True), name="static")
