import imaplib
import email
import email.header
import email.utils
import html
import os
import requests
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from datetime import datetime, timezone

def _load_env_file():
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        k, v = k.strip(), v.strip().strip('"').strip("'")
                        if k:
                            os.environ[k] = v
        except Exception:
            pass

_load_env_file()

import mail_rag

# ── Config ────────────────────────────────────────────────────────────────────
EMAIL    = os.environ.get("GMAIL_USER", "your_email@example.com")
PASSWORD = os.environ.get("GMAIL_APP_PASS", "your_gmail_app_password")

OLLAMA_URL     = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", 45))

MODELS = ["phi3:latest", "mistral:latest"]

CLASSIFY_WORKERS = int(os.environ.get("CLASSIFY_WORKERS", 2))

VALID_LABELS = {"IMPORTANT", "NORMAL", "LOW", "SPAM"}

# ── Telegram Config ───────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "your_bot_token_here")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID", "your_chat_id_here")
TELEGRAM_ENABLED   = True

def send_telegram(text: str, reply_markup: dict = None) -> None:
    """Send a message via Telegram bot. Silently skips if token not configured or disabled."""
    if not TELEGRAM_ENABLED or not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN == "your_bot_token_here":
        return
    try:
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json=payload,
            timeout=10,
        )
    except Exception as e:
        print(f"  [Telegram error] {e}")


def format_telegram_message(subject: str, sender: str, source: str, body: str) -> tuple[str, dict]:
    sender_esc = html.escape(sender or "Unknown")
    subject_esc = html.escape(subject or "(No Subject)")
    source_esc = html.escape(source or "classifier")

    # Extract first line and summary snippet
    body_clean = (body or "").strip().replace("\r", "")
    lines = [l.strip() for l in body_clean.split("\n") if l.strip()]
    first_line = lines[0] if lines else "No body content"
    if len(first_line) > 120:
        first_line = first_line[:117] + "..."
    first_line_esc = html.escape(first_line)

    summary_text = "\n".join(lines[:3]) if lines else "No summary available."
    if len(summary_text) > 250:
        summary_text = summary_text[:247] + "..."
    summary_esc = html.escape(summary_text)

    # Why flagged description
    if "whitelist" in source_esc.lower():
        why_flagged = f"Priority sender whitelist ({source_esc})"
    elif "rule" in source_esc.lower():
        why_flagged = f"Hard regex rule match ({source_esc})"
    else:
        why_flagged = f"LLM evaluated ({source_esc})"

    text = (
        f"🔥 <b>IMPORTANT — Academics, Exams &amp; Career</b>\n\n"
        f"<b>From:</b> {sender_esc}\n"
        f"<b>Subject:</b> {subject_esc}\n\n"
        f"📅 <b>Received:</b> Just now\n"
        f"🎯 <b>Why flagged:</b> {why_flagged}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Summary:</b>\n"
        f"{summary_esc}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💬 <b>First line:</b> \"{first_line_esc}\""
    )

    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "📬 Open in Gmail", "url": "https://mail.google.com"}
            ]
        ]
    }

    return text, reply_markup

# ── Student profile ───────────────────────────────────────────────────────────
PROFILE = """
Student profile:
- Name: Sai Srikar
- College: Rajalakshmi Engineering College (REC), Chennai
- Batch: 2025–2029 (currently 1st year, 2nd semester)
- Department: AI & Data Science (AI-DS), Honours in Cybersecurity
- Interests: AI/ML, cybersecurity, software dev, investing, competitive programming
- Active in: tech clubs (IEEE, AWS Cloud Club, GDG, Elite Club IT, Cyber Sentinels)
- NOT interested in: sports, photography, fine arts, mechanical/aero dept content
"""

# ── Priority senders ──────────────────────────────────────────────────────────
PRIORITY_SENDERS = [
    "emailexchange@collpoll.com",
    "orders@ccavenue.com",
    "coe@rajalakshmi.edu.in",
    "training@rajalakshmi.edu.in",
    "placementexecutive1@rajalakshmi.edu.in",
    "placement@rajalakshmi.edu.in",
    "no-reply@classroom.google.com",
    "manager.it@rajalakshmi.edu.in",
]

COLLEGE_DOMAINS = ["rajalakshmi.edu.in", "classroom.google.com"]

# ── Hard rules ────────────────────────────────────────────────────────────────
_RAW_RULES = [
    (r"\btime.?table\b|\bcat\s*(i|ii|1|2)\b|\bese\b|\brecat\b",             "IMPORTANT"),
    (r"exam.*instruction|internal.*mark|grade|result|gpa|cgpa",              "IMPORTANT"),
    (r"deadline|last date|due date|submission.*due",                          "IMPORTANT"),
    (r"od list|od letter|on.?duty",                                           "IMPORTANT"),
    (r"counselling|mentor|advisor",                                           "IMPORTANT"),
    (r"attendance|arrear|detained|shortage",                                  "IMPORTANT"),
    (r"holiday|circular.*holiday|election.*holiday",                          "IMPORTANT"),
    (r"placement|internship|vip.*program|cisco.*vip",                         "IMPORTANT"),
    (r"hackathon|ideathon|designathon|innovation.*compet",                    "IMPORTANT"),
    (r"cybersecurity|cyber.?sentinel|ethical.?hack|ctf\b|capture.the.flag",  "IMPORTANT"),
    (r"\bai\b.*workshop|\bml\b.*workshop|machine.?learning.*event",           "IMPORTANT"),
    (r"python.*workshop|data.?science.*event|analytica",                      "IMPORTANT"),
    (r"git.*workshop|github.*workshop|devops.*workshop",                      "IMPORTANT"),
    (r"cloud.*workshop|aws.*workshop|aws.*event",                             "IMPORTANT"),
    (r"competitive.*programming|leetcode|codeforces|cp.*contest",             "IMPORTANT"),
    (r"xypher|iitm.*hackathon|road.?safety.*hack",                            "IMPORTANT"),
    (r"security alert|suspicious.*sign.?in|unauthorized.*access",             "IMPORTANT"),
    (r"no-reply@classroom\.google\.com",                                      "IMPORTANT"),
    (r"toastmasters|emcee|mic.?mastery|public.?speaking",                    "NORMAL"),
    (r"rotaract|ryla|leadership.*journey",                                    "NORMAL"),
    (r"congratulations|felicitat|proud.*to.*announce",                        "NORMAL"),
    (r"podcast|ep\.\s*\d|episode\s*\d",                                       "NORMAL"),
    (r"investiture|inaugur",                                                  "NORMAL"),
    (r"eramix|design.a.thon(?!.*ai)|gdg(?!.*ai|.*ml|.*hack)",               "NORMAL"),
    (r"recruitment.*open|applications.*open(?!.*ai|.*cyber|.*cloud)",        "NORMAL"),
    (r"newsletter|vol\s*[\.:]\s*\d|issue\s*[\.:]\s*\d|digest",              "LOW"),
    (r"mech.?times|aero.*newsletter|rectrix|csbs.*newsletter",               "LOW"),
    (r"humsci|hod.?maths.*newsletter",                                        "LOW"),
    (r"messages-noreply@linkedin\.com",                                       "LOW"),
    (r"networkchuck|academy.*skill.?drop",                                    "LOW"),
    (r"openai.*update|chatgpt.*new.?feature|meet chatgpt",                   "LOW"),
    (r"arm.?wrestling|sports.*trial|cricket|football|basket.?ball",          "LOW"),
    (r"photography|fine.?arts|cultural.*event",                              "LOW"),
    (r"unsubscribe.*click|click.*unsubscribe",                               "SPAM"),
    (r"limited.?time.?offer|exclusive.*deal|buy now|shop now",               "SPAM"),
    (r"you.*won|prize.*claim|free.*gift",                                    "SPAM"),
    (r"shortlisted.*final.*seats|last.*\d.*seats.*left",                    "SPAM"),
]

HARD_RULES = [(re.compile(p, re.IGNORECASE), l) for p, l in _RAW_RULES]


# ── Helpers ───────────────────────────────────────────────────────────────────

def decode_header_value(value: str) -> str:
    parts = email.header.decode_header(value or "")
    decoded = []
    for part, charset in parts:
        if isinstance(part, bytes):
            try:
                decoded.append(part.decode(charset or "utf-8", errors="ignore"))
            except (LookupError, ValueError):
                decoded.append(part.decode("utf-8", errors="ignore"))
        else:
            decoded.append(part)
    return "".join(decoded)


def extract_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(errors="ignore")
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    return re.sub(r"<[^>]+>", " ", payload.decode(errors="ignore"))
    payload = msg.get_payload(decode=True)
    return payload.decode(errors="ignore") if payload else ""


def get_email_age_days(msg) -> int:
    try:
        parsed = email.utils.parsedate_to_datetime(msg.get("Date", ""))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - parsed).days
    except Exception:
        return 0


def is_priority_sender(sender: str) -> bool:
    return any(p in sender.lower() for p in PRIORITY_SENDERS)


def extract_sender_email(sender: str) -> str:
    """Extract raw email address from 'Name <email>' format."""
    match = re.search(r"<([^>]+)>", sender)
    return match.group(1) if match else sender.strip()


# ── Classification ────────────────────────────────────────────────────────────

def apply_hard_rules(subject: str, sender: str, body: str) -> str | None:
    full = f"{sender} {subject} {body[:400]}"
    for pattern, label in HARD_RULES:
        if pattern.search(full):
            return label
    return None


def _call_model(model: str, prompt: str) -> str | None:
    try:
        r = requests.post(
            OLLAMA_URL,
            json={"model": model, "prompt": prompt, "stream": False},
            timeout=OLLAMA_TIMEOUT,
        )
        r.raise_for_status()
        raw = r.json()["response"].strip().upper()
        for word in raw.split():
            if word.strip(".,!?") in VALID_LABELS:
                return word.strip(".,!?")
    except Exception as e:
        print(f"  [model:{model}] {e}")
    return None


def classify_with_llm(subject: str, sender: str, body: str) -> tuple[str, str]:
    rag_context = mail_rag.rag_engine.format_rag_prompt_context(subject, sender, body, k=3)

    prompt = f"""{PROFILE}

You are classifying emails for this student. Use the profile above to judge relevance.

Categories:
IMPORTANT — directly affects academics, career, or high-value tech opportunity:
  • Exam/CAT/ESE timetables, deadlines, grade releases, attendance warnings
  • Internship/placement with a real registration deadline
  • Workshops/events in: AI, ML, cybersecurity, cloud, competitive programming, software dev
  • Direct instructions from HOD, professors, COE, principal, or placement cell
  • Security alerts from Google/bank

NORMAL — college life, no urgent action needed:
  • General club events, social workshops (public speaking, leadership)
  • Announcements, circulars, congratulations

LOW — informational only:
  • Newsletters, non-AI-DS dept content, LinkedIn updates
  • Sports, photography, fine arts, cultural events

SPAM — unsolicited or irrelevant:
  • Marketing, ads, promotions, sketchy internship offers

Rules:
- rajalakshmi.edu.in sender ≠ automatically IMPORTANT; judge by content
- Student is 1st year 2nd sem — senior-batch content is LOW
- Batch 2025–2029; content for 2023 batch or older = LOW
- When in doubt, pick the LOWER category
{rag_context}
Email:
Subject: {subject}
From: {sender}
Body (first 800 chars): {body[:800]}

Reply with ONE WORD only — IMPORTANT, NORMAL, LOW, or SPAM."""

    results: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=len(MODELS)) as pool:
        futures = {pool.submit(_call_model, m, prompt): m for m in MODELS}
        for future in as_completed(futures):
            label = future.result()
            if label:
                results[futures[future]] = label

    if not results:
        return "NORMAL", "fallback"

    vote = Counter(results.values()).most_common(1)[0][0]
    winner = next(m for m, l in results.items() if l == vote)
    return vote, winner


def classify_email(subject: str, sender: str, body: str) -> tuple[str, str]:
    if is_priority_sender(sender):
        hard = apply_hard_rules(subject, sender, body)
        if hard:
            return hard, "whitelist+rule"
        label, model = classify_with_llm(subject, sender, body)
        return label, f"whitelist+{model}"

    hard = apply_hard_rules(subject, sender, body)
    if hard:
        return hard, "rule"

    label, model = classify_with_llm(subject, sender, body)
    return label, model


def connect_imap_fresh() -> imaplib.IMAP4_SSL:
    """Establish a brand new, clean IMAP4_SSL connection with retry logic."""
    for attempt in range(3):
        try:
            m = imaplib.IMAP4_SSL("imap.gmail.com")
            m.login(EMAIL, PASSWORD)
            m.select("inbox")
            return m
        except Exception as e:
            if attempt == 2:
                raise e
            time.sleep(1)


def apply_action(mail_conn, num: bytes, msg, label: str, sender: str) -> tuple[str, bool]:
    """Returns (description, kept_in_inbox). Handles IMAP socket resets & SSL BAD_LENGTH safely."""
    age_days = get_email_age_days(msg)
    is_old   = age_days > 90
    priority = is_priority_sender(sender)

    active_conn = mail_conn

    def _exec_imap(cmd, *args):
        nonlocal active_conn
        try:
            return getattr(active_conn, cmd)(*args)
        except Exception:
            try:
                # Re-create brand new SSL socket connection to clear stale/corrupt SSL buffer
                active_conn = connect_imap_fresh()
                return getattr(active_conn, cmd)(*args)
            except Exception as e:
                print(f"  [IMAP Exec Error] {e}")

    def trash():
        _exec_imap("copy", num, "[Gmail]/Trash")
        _exec_imap("store", num, "+FLAGS", "\\Deleted")

    def archive():
        _exec_imap("copy", num, "[Gmail]/All Mail")
        _exec_imap("store", num, "+FLAGS", "\\Deleted")

    if priority:
        if is_old:
            trash()
            return f"Trashed (Priority sender but {age_days}d old)", False
        if label == "IMPORTANT":
            return "Kept in INBOX (Priority sender & IMPORTANT)", True
        elif label == "NORMAL":
            return "Kept in INBOX (Priority sender & NORMAL)", False
        else:
            archive()
            return f"Archived → All Mail (Priority sender & {label})", False

    if label == "IMPORTANT":
        if is_old:
            trash()
            return f"Trashed (IMPORTANT but {age_days}d old)", False
        else:
            archive()
            return "Archived → All Mail", False

    trash()
    return f"Trashed ({label})", False


# ── Colors ────────────────────────────────────────────────────────────────────
COLORS = {
    "IMPORTANT": "\033[91m",
    "NORMAL":    "\033[93m",
    "LOW":       "\033[94m",
    "SPAM":      "\033[90m",
    "RESET":     "\033[0m",
}

def colored(text: str, label: str) -> str:
    return f"{COLORS.get(label, '')}{text}{COLORS['RESET']}"

_print_lock = threading.Lock()


# ── Classify worker ───────────────────────────────────────────────────────────

def classify_worker(item: dict) -> dict:
    t0 = time.perf_counter()
    label, source = classify_email(item["subject"], item["sender"], item["body"])
    elapsed = time.perf_counter() - t0
    return {**item, "label": label, "source": source, "elapsed": elapsed}


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    t_start = time.perf_counter()

    print("Connecting to Gmail...")
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    mail.login(EMAIL, PASSWORD)
    mail.select("inbox")

    status, messages = mail.search(None, "UNSEEN")
    if status != "OK" or not messages[0]:
        print("No unread emails.")
        mail.logout()
        return

    nums = messages[0].split()
    print(f"Found {len(nums)} unread email(s).\n")

    # ── Phase 1: Sequential IMAP fetch (one stable connection) ───────────────
    print("Fetching emails...")
    raw_emails: list[dict] = []

    for num in nums:
        status, data = mail.fetch(num, "(RFC822)")
        raw = None
        for part in data:
            if isinstance(part, tuple) and len(part) >= 2 and part[1] is not None:
                raw = part[1]
                break
        if raw is None:
            print(f"  [WARN] Could not fetch message {num}, skipping.")
            continue

        msg     = email.message_from_bytes(raw)
        subject = decode_header_value(msg["subject"] or "(no subject)")
        sender  = msg["from"] or ""
        body    = extract_body(msg)

        raw_emails.append({
            "num": num, "msg": msg,
            "subject": subject, "sender": sender, "body": body,
        })

    print(f"Fetched {len(raw_emails)} emails. Classifying in parallel...\n")

    # ── Phase 2: Parallel classification (no IMAP) ───────────────────────────
    classified: list[dict] = []

    with ThreadPoolExecutor(max_workers=CLASSIFY_WORKERS) as pool:
        futures = {pool.submit(classify_worker, item): item for item in raw_emails}
        for future in as_completed(futures):
            result = future.result()
            classified.append(result)

            label   = result["label"]
            source  = result["source"]
            subject = result["subject"]
            sender  = result["sender"]
            elapsed = result["elapsed"]

            with _print_lock:
                print(
                    f"{colored(f'[{label}]', label):<20} "
                    f"[{source:<22}] "
                    f"{subject[:45]!r}"
                )
                print(f"{'':20}   From: {sender}")
                print(f"{'':20}   Classified in {elapsed:.1f}s\n")

    # ── Phase 3: IMAP actions + Telegram notifications ────────────────────────
    stats = Counter()
    print("Applying actions...")

    for result in classified:
        label  = result["label"]
        stats[label] += 1

        action_desc, kept_in_inbox = apply_action(
            mail, result["num"], result["msg"], label, result["sender"]
        )

        print(f"  {colored(label, label):<20} → {action_desc}")

        # Send Telegram alert only for IMPORTANT emails kept in inbox
        if kept_in_inbox:
            tg_msg, reply_markup = format_telegram_message(
                result["subject"], result["sender"], result["source"], result["body"]
            )
            send_telegram(tg_msg, reply_markup)
            print(f"  {'':18} ✈ Telegram sent → {result['sender']}")

    mail.expunge()

    # ── Summary ───────────────────────────────────────────────────────────────
    total = time.perf_counter() - t_start
    print(f"\n{'─' * 65}")
    print("Summary:")
    for lbl in ("IMPORTANT", "NORMAL", "LOW", "SPAM"):
        print(f"  {colored(lbl, lbl):<20} {stats[lbl]}")
    print(f"\n  Total time : {total:.1f}s  ({len(classified)} emails)")
    print(f"  Avg / email: {total/max(len(classified),1):.1f}s")
    print(f"{'─' * 65}")

    mail.logout()
    print("Done.")


if __name__ == "__main__":
    main()