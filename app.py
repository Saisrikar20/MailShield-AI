import asyncio
import email
import html
import imaplib
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import mail_rag

import emailclassifier as ec

app = FastAPI(title="Email Classifier & Intelligent Inbox Manager API")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global in-memory storage for processed email history
PROCESSED_EMAILS: list[dict] = []
STATS_COUNTER = Counter({"IMPORTANT": 0, "NORMAL": 0, "LOW": 0, "SPAM": 0})
SCAN_LOGS: list[dict] = []
IS_SCANNING = False


def sync_processed_emails_from_rag():
    """Auto-restore email history & golden vectors from persistent mail_vector_store.json on server startup."""
    for doc in mail_rag.rag_engine.documents:
        record = {
            "id": doc.get("email_id") or doc.get("id"),
            "subject": doc.get("subject", ""),
            "sender": doc.get("sender", ""),
            "label": doc.get("label", "NORMAL"),
            "source": "user_taught_rag" if doc.get("is_golden") else "ollama_rag",
            "action": doc.get("action", "Saved in RAG"),
            "kept_in_inbox": doc.get("label") == "IMPORTANT",
            "telegram_sent": False,
            "elapsed": 0.0,
            "timestamp": doc.get("timestamp", "RAG Store"),
            "body_snippet": doc.get("body_snippet", ""),
        }
        if not any(p["id"] == record["id"] for p in PROCESSED_EMAILS):
            PROCESSED_EMAILS.append(record)
            STATS_COUNTER[record["label"]] += 1

sync_processed_emails_from_rag()

# ── REST API Endpoints ────────────────────────────────────────────────────────

@app.get("/api/stats")
def get_stats():
    """Return overall metrics, model info, and configuration status."""
    ollama_online = False
    try:
        r = ec.requests.get(ec.OLLAMA_URL.replace("/api/generate", "/api/tags"), timeout=3)
        ollama_online = r.status_code == 200
    except Exception:
        ollama_online = False

    return {
        "stats": dict(STATS_COUNTER),
        "total_processed": len(PROCESSED_EMAILS),
        "ollama_online": ollama_online,
        "models": ec.MODELS,
        "telegram_configured": bool(ec.TELEGRAM_BOT_TOKEN and ec.TELEGRAM_BOT_TOKEN != "your_bot_token_here"),
        "telegram_enabled": ec.TELEGRAM_ENABLED,
        "priority_senders_count": len(ec.PRIORITY_SENDERS),
        "hard_rules_count": len(ec.HARD_RULES),
        "is_scanning": IS_SCANNING,
    }


@app.get("/api/emails")
def get_emails(label: str = None, search: str = None):
    """Retrieve processed email history with optional category filtering & search."""
    results = PROCESSED_EMAILS
    if label and label.upper() in ec.VALID_LABELS:
        results = [e for e in results if e.get("label") == label.upper()]
    if search:
        s = search.lower()
        results = [
            e for e in results
            if s in e.get("subject", "").lower() or s in e.get("sender", "").lower() or s in e.get("body_snippet", "").lower()
        ]
    return {"emails": results, "count": len(results)}


@app.get("/api/config")
def get_config():
    """Return student profile, priority senders, active models, and rules."""
    return {
        "profile": ec.PROFILE,
        "priority_senders": ec.PRIORITY_SENDERS,
        "raw_rules": [(p, l) for p, l in ec._RAW_RULES],
        "email": ec.EMAIL,
        "workers": ec.CLASSIFY_WORKERS,
        "telegram_enabled": ec.TELEGRAM_ENABLED,
        "active_models": ec.MODELS,
    }


@app.get("/api/ollama/models")
def get_ollama_models():
    """Fetch installed local models from Ollama API."""
    installed = []
    try:
        r = ec.requests.get(ec.OLLAMA_URL.replace("/api/generate", "/api/tags"), timeout=3)
        if r.status_code == 200:
            models_data = r.json().get("models", [])
            installed = [m.get("name") for m in models_data if "name" in m]
    except Exception:
        pass
    if not installed:
        installed = list(dict.fromkeys(ec.MODELS + ["phi3:latest", "mistral:latest", "llama3:latest", "gemma:latest"]))
    return {"installed_models": installed, "active_models": ec.MODELS}


@app.post("/api/config/telegram")
async def toggle_telegram(request: Request):
    """Toggle Telegram bot notifications ON/OFF."""
    data = await request.json()
    enabled = bool(data.get("enabled", True))
    ec.TELEGRAM_ENABLED = enabled
    return {"message": f"Telegram notifications set to {enabled}", "telegram_enabled": ec.TELEGRAM_ENABLED}


@app.post("/api/config/models")
async def update_active_models(request: Request):
    """Update active Ollama models for email classification."""
    data = await request.json()
    models = data.get("models", [])
    if not models or not isinstance(models, list):
        raise HTTPException(status_code=400, detail="At least one valid model must be selected.")
    ec.MODELS = models
    return {"message": f"Active models updated", "active_models": ec.MODELS}


@app.post("/api/config/profile")
async def update_profile(request: Request):
    """Update student profile context used by Ollama LLMs."""
    data = await request.json()
    new_profile = data.get("profile", "").strip()
    if not new_profile:
        raise HTTPException(status_code=400, detail="Profile text cannot be empty.")
    ec.PROFILE = new_profile
    return {"message": "Profile updated successfully", "profile": ec.PROFILE}


@app.post("/api/teach")
async def teach_model_correction(request: Request):
    """Save explicit user category re-labeling as a golden RAG training demonstration."""
    data = await request.json()
    email_id = data.get("email_id")
    corrected_label = data.get("corrected_label", "").upper()

    if not email_id or corrected_label not in ec.VALID_LABELS:
        raise HTTPException(status_code=400, detail="Invalid email ID or label.")

    target = next((e for e in PROCESSED_EMAILS if str(e.get("id")) == str(email_id)), None)
    if not target:
        raise HTTPException(status_code=404, detail="Email record not found.")

    old_label = target["label"]
    target["label"] = corrected_label
    target["source"] = "user_taught_rag"

    # Index into RAG vector engine as golden training demonstration
    mail_rag.rag_engine.teach_model(
        email_id=target["id"],
        subject=target["subject"],
        sender=target["sender"],
        body=target.get("body_snippet", ""),
        corrected_label=corrected_label,
    )

    return {
        "message": f"Successfully re-labeled email #{email_id} from {old_label} to {corrected_label}. Golden RAG vector stored!",
        "email": target,
    }


@app.post("/api/rag/search")
async def semantic_rag_search(request: Request):
    """Perform semantic vector RAG search across scanned inbox emails."""
    data = await request.json()
    query = data.get("query", "").strip()
    results = mail_rag.rag_engine.search_inbox(query, PROCESSED_EMAILS, k=10)
    return {"query": query, "results": results, "count": len(results)}


@app.post("/api/config/priority-sender")
async def add_priority_sender(request: Request):
    """Add a new priority sender email address."""
    data = await request.json()
    sender = data.get("sender", "").strip().lower()
    if not sender:
        raise HTTPException(status_code=400, detail="Sender email is required.")
    if sender not in ec.PRIORITY_SENDERS:
        ec.PRIORITY_SENDERS.append(sender)
    return {"message": f"Added {sender} to priority senders", "priority_senders": ec.PRIORITY_SENDERS}


@app.delete("/api/config/priority-sender")
async def remove_priority_sender(sender: str):
    """Remove a priority sender email address."""
    s = sender.strip().lower()
    if s in ec.PRIORITY_SENDERS:
        ec.PRIORITY_SENDERS.remove(s)
    return {"message": f"Removed {s} from priority senders", "priority_senders": ec.PRIORITY_SENDERS}


@app.post("/api/test-classify")
async def test_classify(request: Request):
    """Run live classification on a single test email without modifying Gmail."""
    data = await request.json()
    subject = data.get("subject", "")
    sender = data.get("sender", "")
    body = data.get("body", "")

    t0 = time.perf_counter()
    label, source = ec.classify_email(subject, sender, body)
    elapsed = time.perf_counter() - t0

    is_priority = ec.is_priority_sender(sender)
    hard_match = ec.apply_hard_rules(subject, sender, body)

    return {
        "label": label,
        "source": source,
        "elapsed_seconds": round(elapsed, 2),
        "is_priority_sender": is_priority,
        "hard_rule_match": hard_match,
    }


# ── Server-Sent Events (SSE) Live Stream Scanner ─────────────────────────────

async def scan_generator() -> AsyncGenerator[str, None]:
    global IS_SCANNING, PROCESSED_EMAILS, STATS_COUNTER
    if IS_SCANNING:
        yield f"data: {json.dumps({'type': 'error', 'message': 'A scan is already in progress'})}\n\n"
        return

    IS_SCANNING = True
    t_start = time.perf_counter()

    try:
        yield f"data: {json.dumps({'type': 'status', 'stage': 'connecting', 'message': 'Connecting to Gmail IMAP...'})}\n\n"
        await asyncio.sleep(0.1)

        # Connect to Gmail (non-blocking)
        mail = await asyncio.to_thread(imaplib.IMAP4_SSL, "imap.gmail.com")
        await asyncio.to_thread(mail.login, ec.EMAIL, ec.PASSWORD)
        await asyncio.to_thread(mail.select, "inbox")

        status, messages = await asyncio.to_thread(mail.search, None, "UNSEEN")
        if status != "OK" or not messages[0]:
            yield f"data: {json.dumps({'type': 'complete', 'message': 'No unread emails found in INBOX.', 'emails_found': 0, 'summary': dict(STATS_COUNTER)})}\n\n"
            await asyncio.to_thread(mail.logout)
            IS_SCANNING = False
            return

        nums = messages[0].split()
        total_emails = len(nums)
        yield f"data: {json.dumps({'type': 'status', 'stage': 'fetching', 'message': f'Found {total_emails} unread email(s). Fetching headers & content...', 'total': total_emails})}\n\n"

        # Phase 1: Fetch raw emails
        raw_emails: list[dict] = []
        for idx, num in enumerate(nums, 1):
            try:
                status, data = await asyncio.to_thread(mail.fetch, num, "(RFC822)")
            except Exception as e:
                print(f"  [IMAP Socket Reset] Reconnecting to Gmail... ({e})")
                mail = await asyncio.to_thread(imaplib.IMAP4_SSL, "imap.gmail.com")
                await asyncio.to_thread(mail.login, ec.EMAIL, ec.PASSWORD)
                await asyncio.to_thread(mail.select, "inbox")
                status, data = await asyncio.to_thread(mail.fetch, num, "(RFC822)")

            raw = None
            for part in data:
                if isinstance(part, tuple) and len(part) >= 2 and part[1] is not None:
                    raw = part[1]
                    break
            if raw is None:
                continue

            msg = email.message_from_bytes(raw)
            subject = ec.decode_header_value(msg["subject"] or "(no subject)")
            sender = msg["from"] or ""
            body = ec.extract_body(msg)

            item = {
                "num": num,
                "msg": msg,
                "subject": subject,
                "sender": sender,
                "body": body,
                "date": msg.get("Date", ""),
            }
            raw_emails.append(item)

            yield f"data: {json.dumps({'type': 'fetched', 'index': idx, 'total': total_emails, 'subject': subject, 'sender': sender})}\n\n"
            await asyncio.sleep(0.05)

        # Phase 2: Parallel classification
        yield f"data: {json.dumps({'type': 'status', 'stage': 'classifying', 'message': f'Classifying {len(raw_emails)} emails using Ollama ({ec.MODELS[0]}, {ec.MODELS[1]}) & Hard Rules...', 'total': len(raw_emails)})}\n\n"

        classified: list[dict] = []
        loop = asyncio.get_running_loop()

        with ThreadPoolExecutor(max_workers=ec.CLASSIFY_WORKERS) as pool:
            futures = [loop.run_in_executor(pool, ec.classify_worker, item) for item in raw_emails]
            done_count = 0
            for fut in asyncio.as_completed(futures):
                result = await fut
                done_count += 1
                classified.append(result)

                lbl = result["label"]
                src = result["source"]
                subj = result["subject"]
                sndr = result["sender"]
                elapsed = result["elapsed"]

                yield f"data: {json.dumps({'type': 'classified', 'index': done_count, 'total': len(raw_emails), 'label': lbl, 'source': src, 'subject': subj, 'sender': sndr, 'elapsed': round(elapsed, 2)})}\n\n"

        # Phase 3: IMAP Actions & Telegram Notifications
        yield f"data: {json.dumps({'type': 'status', 'stage': 'actions', 'message': 'Applying IMAP actions (Trash/Archive/Inbox) and sending Telegram alerts...'})}\n\n"

        # Re-establish fresh IMAP SSL connection to prevent SSL BAD_LENGTH errors after LLM inference wait
        try:
            mail = await asyncio.to_thread(ec.connect_imap_fresh)
        except Exception as e:
            print(f"  [IMAP Refresh Error] {e}")

        scan_batch_results = []
        for idx, result in enumerate(classified, 1):
            lbl = result["label"]
            STATS_COUNTER[lbl] += 1

            action_desc, kept_in_inbox = await asyncio.to_thread(
                ec.apply_action, mail, result["num"], result["msg"], lbl, result["sender"]
            )

            telegram_sent = False
            if kept_in_inbox:
                tg_msg, reply_markup = ec.format_telegram_message(
                    result["subject"], result["sender"], result["source"], result["body"]
                )
                ec.send_telegram(tg_msg, reply_markup)
                telegram_sent = True

            record = {
                "id": len(PROCESSED_EMAILS) + 1,
                "subject": result["subject"],
                "sender": result["sender"],
                "label": lbl,
                "source": result["source"],
                "action": action_desc,
                "kept_in_inbox": kept_in_inbox,
                "telegram_sent": telegram_sent,
                "elapsed": round(result["elapsed"], 2),
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "body_snippet": result["body"][:300] + "..." if len(result["body"]) > 300 else result["body"],
            }
            PROCESSED_EMAILS.insert(0, record)
            scan_batch_results.append(record)

            # Auto-index into Mail RAG Vector Store
            try:
                mail_rag.rag_engine.index_email(
                    email_id=record["id"],
                    subject=record["subject"],
                    sender=record["sender"],
                    body=record["body_snippet"],
                    label=record["label"],
                )
            except Exception as e:
                print(f"  [RAG Index Warning] {e}")

            yield f"data: {json.dumps({'type': 'action_applied', 'index': idx, 'total': len(classified), 'email': record})}\n\n"
            await asyncio.sleep(0.05)

        await asyncio.to_thread(mail.expunge)
        await asyncio.to_thread(mail.logout)

        total_time = round(time.perf_counter() - t_start, 2)
        yield f"data: {json.dumps({'type': 'complete', 'message': f'Scan finished in {total_time}s across {len(classified)} email(s).', 'emails_processed': len(classified), 'total_time': total_time, 'summary': dict(STATS_COUNTER)})}\n\n"

    except Exception as e:
        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
    finally:
        IS_SCANNING = False


@app.get("/api/scan/stream")
async def stream_scan():
    """Server-Sent Events endpoint to stream live classification progress."""
    return StreamingResponse(
        scan_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Static Files & Frontend Mount ─────────────────────────────────────────────
static_dir = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir)

app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", response_class=HTMLResponse)
def serve_index():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>Email Classifier API is running. Build front-end in static/index.html</h1>"


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
