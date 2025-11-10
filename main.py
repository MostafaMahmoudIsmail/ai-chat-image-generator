import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import List
from google import genai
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
        # حوّل الرسائل لهيكل contents الصحيح
        contents = []
        for m in req.messages:
            parts = []
            if m.content:
                parts.append({"text": m.content})
            contents.append({"role": m.role, "parts": parts or [{"text": ""}]})

        resp = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=contents
        )

        # استخراج نص الرد بشكل متين
        reply = ""
        if getattr(resp, "candidates", None):
            cand = resp.candidates[0]
            if getattr(cand, "content", None) and getattr(cand.content, "parts", None):
                for p in cand.content.parts:
                    if hasattr(p, "text") and p.text:
                        reply += p.text
        if not reply:
            # أحيانًا resp.text بتكون موجودة؛ نجربها
            reply = getattr(resp, "text", "") or ""

        if not reply:
            reply = "(no reply)"

        return ChatResponse(reply=reply)

    except Exception as e:
        # اطبع الاستثناء كاملًا عشان تعرف السبب الحقيقي في اللوج
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ---- نقطة إنشاء الصور ----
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


# ====== إضافات RAG على Mongo Atlas Search (knnBeta) ======

# Imports إضافية لـ RAG
import io as _io
import re as _re
from typing import Optional
from fastapi import UploadFile, File, Form
from pymongo import MongoClient
from openai import OpenAI
from pypdf import PdfReader
from docx import Document as DocxDocument
import tiktoken
from fastapi import UploadFile
import mimetypes



OPENAI_API_KEY = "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"            # ← اكتب مفتاح OpenAI هنا
MONGODB_URI = "mongodb+srv://mostafa:mostafa@cluster0.x0zuqdm.mongodb.net/?appName=Cluster0"             
MONGODB_DB = "ai"
MONGODB_COL = "ai"
OPENAI_EMBED_MODEL = "text-embedding-3-small"
OPENAI_CHAT_MODEL = "gpt-4o-mini"


ATLAS_SEARCH_INDEX = "knnVector"


if not OPENAI_API_KEY:
    print("⚠️ OPENAI_API_KEY is empty. Set it to use RAG endpoints.")
_openai_client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

if not MONGODB_URI:
    print("⚠️ MONGODB_URI is empty. Set it to connect Atlas for RAG.")
_mongo = MongoClient(MONGODB_URI) if MONGODB_URI else None
_col = _mongo[MONGODB_DB][MONGODB_COL] if _mongo else None


class RAGChatRequest(BaseModel):
    question: str
    top_k: int = 5

class RAGChatResponse(BaseModel):
    reply: str
    sources: List[str]


_TOKEN_LIMIT = 600
_OVERLAP = 60

def _extract_text_from_file(upload: UploadFile) -> str:
    name = (upload.filename or "").lower()
    content = upload.file.read()
    if name.endswith(".pdf"):
        reader = PdfReader(_io.BytesIO(content))
        return "\n".join([p.extract_text() or "" for p in reader.pages])
    if name.endswith(".docx"):
        doc = DocxDocument(_io.BytesIO(content))
        return "\n".join([p.text for p in doc.paragraphs])
    return content.decode("utf-8", errors="ignore")

def _clean_text(text: str) -> str:
    return _re.sub(r"[ \t]+", " ", text).strip()

def _chunk_text(text: str) -> List[str]:
    enc = tiktoken.get_encoding("cl100k_base")
    toks = enc.encode(text)
    chunks = []
    start = 0
    while start < len(toks):
        end = min(start + _TOKEN_LIMIT, len(toks))
        chunk = enc.decode(toks[start:end])
        if chunk.strip():
            chunks.append(chunk)
        start = max(0, end - _OVERLAP)
    return chunks

def _embed_texts(texts: List[str]) -> List[List[float]]:
    if _openai_client is None:
        raise RuntimeError("OPENAI_API_KEY is missing")
    resp = _openai_client.embeddings.create(model=OPENAI_EMBED_MODEL, input=texts)
    return [d.embedding for d in resp.data]

def _store_chunks(chunks: List[str], source: str):
    if _col is None:
        raise RuntimeError("MONGODB_URI is missing")
    embeddings = _embed_texts(chunks)
    docs = [{"text": c, "source": source, "embedding": e} for c, e in zip(chunks, embeddings)]
    if docs:
        _col.insert_many(docs)

def _search_similar(query: str, top_k: int = 5) -> List[dict]:
    if _col is None:
        raise RuntimeError("MONGODB_URI is missing")
    q_vec = _embed_texts([query])[0]
    pipeline = [
        {
            "$search": {
                "index": ATLAS_SEARCH_INDEX,
                "knnBeta": {
                    "path": "embedding",
                    "vector": q_vec,
                    "k": top_k,
                    "numCandidates": max(top_k * 20, 200)
                }
            }
        },
        {"$project": {"text": 1, "source": 1, "_id": 0}}
    ]
    return list(_col.aggregate(pipeline))


@app.post("/api/rag/upload")
def rag_upload(file: UploadFile = File(...), source: Optional[str] = Form(None)):
    try:
        text = _extract_text_from_file(file)
        text = _clean_text(text)
        chunks = _chunk_text(text)
        _store_chunks(chunks, source or (file.filename or "unknown"))
        return {"ok": True, "chunks": len(chunks)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/rag/chat", response_model=RAGChatResponse)
def rag_chat(req: RAGChatRequest):
    try:
        hits = _search_similar(req.question, top_k=req.top_k)
        context = "\n\n".join([f"[{i+1}] ({h['source']})\n{h['text']}" for i, h in enumerate(hits)])
        system = (
            "You are a helpful assistant. Answer ONLY from the provided context. "
            "If the answer is not in the context, say you don't know.\n\n"
            f"CONTEXT:\n{context}"
        )
        if _openai_client is None:
            raise RuntimeError("OPENAI_API_KEY is missing")
        comp = _openai_client.chat.completions.create(
            model=OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": f"Question: {req.question}"}
            ],
            temperature=0.2
        )
        answer = comp.choices[0].message.content.strip()
        sources = list({h["source"] for h in hits})
        return RAGChatResponse(reply=answer, sources=sources)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))







def _summarize_text_for_prompt(text: str, limit_chars: int = 4000) -> str:
    text = _clean_text(text)
    return text[:limit_chars]


from fastapi import Form

from fastapi import Form

def _as_text_part(s: str):
    s = (s or "").strip()
    return {"text": s} if s else {"text": ""}

@app.post("/api/chat-with-attachments", response_model=ChatResponse)
async def chat_with_attachments(
    messages_json: str = Form(...),
    files: List[UploadFile] = File(default=[])
):

    try:
        import json
        msgs_raw = json.loads(messages_json)
        msgs = [ChatMessage(**m) for m in msgs_raw]

     
        contents: List[dict] = []
        for m in msgs:
            contents.append({
                "role": m.role,
                "parts": [_as_text_part(m.content)]
            })

      
        if not contents or contents[-1]["role"] != "user":
            contents.append({"role": "user", "parts": [_as_text_part("")]})

      
        attachments_text_blocks = []

        for up in files or []:
            mime_guess, _ = mimetypes.guess_type(up.filename or "")
            mime = mime_guess or (up.content_type or "application/octet-stream")
            data = await up.read()

           
            if mime.startswith("image/"):
                b64 = base64.b64encode(data).decode("utf-8")
                contents[-1]["parts"].append({
                    "inline_data": {
                        "mime_type": mime,
                        "data": b64
                    }
                })
                attachments_text_blocks.append(f"[Image: {up.filename}]")

            elif (up.filename or "").lower().endswith(".pdf"):
                try:
                    reader = PdfReader(_io.BytesIO(data))
                    raw = "\n".join([(p.extract_text() or "") for p in reader.pages])
                    attachments_text_blocks.append(
                        f"[PDF: {up.filename}]\n{_summarize_text_for_prompt(raw)}"
                    )
                except Exception:
                    attachments_text_blocks.append(f"[PDF: {up.filename}] (تعذر استخراج النص)")

        
            elif (up.filename or "").lower().endswith(".docx"):
                try:
                    doc = DocxDocument(_io.BytesIO(data))
                    raw = "\n".join([p.text for p in doc.paragraphs])
                    attachments_text_blocks.append(
                        f"[DOCX: {up.filename}]\n{_summarize_text_for_prompt(raw)}"
                    )
                except Exception:
                    attachments_text_blocks.append(f"[DOCX: {up.filename}] (تعذر استخراج النص)")

         
            else:
                try:
                    raw = data.decode("utf-8", errors="ignore")
                    attachments_text_blocks.append(
                        f"[FILE: {up.filename}]\n{_summarize_text_for_prompt(raw)}"
                    )
                except Exception:
                    attachments_text_blocks.append(f"[FILE: {up.filename}] (ملف ثنائي غير مدعوم)")

     
        if attachments_text_blocks:
            joined = "\n\n--- ATTACHMENTS ---\n" + "\n\n".join(attachments_text_blocks)
            contents[-1]["parts"].append(_as_text_part(joined))

     
        resp = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=contents
        )

      
        reply = ""
        if getattr(resp, "candidates", None):
            cand = resp.candidates[0]
            if getattr(cand, "content", None) and getattr(cand.content, "parts", None):
                for p in cand.content.parts:
                    if hasattr(p, "text") and p.text:
                        reply += p.text
        if not reply:
            reply = getattr(resp, "text", "") or ""

        if not reply:
            reply = "(no reply)"

        return ChatResponse(reply=reply)

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ---- واجهة الويب ----
app.mount("/", StaticFiles(directory="static", html=True), name="static")
