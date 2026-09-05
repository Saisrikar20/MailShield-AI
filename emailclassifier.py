import imaplib
import logging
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

logger = logging.getLogger('mailshield')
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
        except Exception as e:
            logging.warning(f'Failed to parse .env file: {e}')

_load_env_file()

import mail_rag

# ── Config ────────────────────────────────────────────────────────────────────
EMAIL    = os.environ.get("GMAIL_USER", "your_email@example.com")
PASSWORD = os.environ.get("GMAIL_APP_PASS", "your_gmail_app_password")

OLLAMA_URL     = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", 45))

MODELS = ["phi3:latest", "mistral:latest"]

CLASSIFY_WORKERS = int(os.environ.get("CLASSIFY_WORKERS", 2))
_LLM_POOL = ThreadPoolExecutor(max_workers=4)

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
        logger.error(f"Telegram error: {e}")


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


# ── Expired Event & Registration Detection ───────────────────────────────────

MONTH_LOOKUP = {
    'jan': 1, 'january': 1,
    'feb': 2, 'february': 2,
    'mar': 3, 'march': 3,
    'apr': 4, 'april': 4,
    'may': 5,
    'jun': 6, 'june': 6,
    'jul': 7, 'july': 7,
    'aug': 8, 'august': 8,
    'sep': 9, 'september': 9, 'sept': 9,
    'oct': 10, 'october': 10,
    'nov': 11, 'november': 11,
    'dec': 12, 'december': 12,
}

EVENT_REGISTRATION_REGEX = re.compile(
    r"\b(register|registration|deadline|last date|due date|apply (before|by|on)|"
    r"held on|scheduled on|valid (till|until|through)|event date|webinar|workshop|"
    r"hackathon|contest|symposium|conference|session|ideathon|summit|bootcamp|recruitment|audition)\b",
    re.IGNORECASE
)

ACADEMIC_EXAM_EXCLUSION_REGEX = re.compile(
    r"\b(time.?table|cat\s*(i|ii|1|2)|ese\b|recat\b|internal.*mark|grade|result|gpa|cgpa|od list|od letter|attendance|arrear|detained)\b",
    re.IGNORECASE
)


def extract_dates_from_text(text: str) -> list[datetime]:
    """Extract candidate dates mentioned in subject or body text."""
    found_dates = []
    current_year = datetime.now().year

    # 1. Matches: "15th August 2026", "15 Aug 2026", "15th August", "15 Aug"
    p1 = re.finditer(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember|t)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*,?\s*(\d{4}|\d{2}))?\b",
        text,
        re.IGNORECASE
    )
    for m in p1:
        try:
            day = int(m.group(1))
            month = MONTH_LOOKUP.get(m.group(2).lower()[:3], 1)
            yr_str = m.group(3)
            if yr_str:
                yr = int(yr_str) if len(yr_str) == 4 else 2000 + int(yr_str)
            else:
                yr = current_year
            found_dates.append(datetime(yr, month, day))
        except (ValueError, OverflowError):
            pass

    # 2. Matches: "August 15, 2026", "Aug 15th 2026", "August 15"
    p2 = re.finditer(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember|t)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}|\d{2}))?\b",
        text,
        re.IGNORECASE
    )
    for m in p2:
        try:
            month = MONTH_LOOKUP.get(m.group(1).lower()[:3], 1)
            day = int(m.group(2))
            yr_str = m.group(3)
            if yr_str:
                yr = int(yr_str) if len(yr_str) == 4 else 2000 + int(yr_str)
            else:
                yr = current_year
            found_dates.append(datetime(yr, month, day))
        except (ValueError, OverflowError):
            pass

    # 3. Matches: "15/08/2026", "15-08-2026", "15.08.2026", "15/08/26"
    p3 = re.finditer(
        r"\b(\d{1,2})[\/\.-](\d{1,2})[\/\.-](\d{4}|\d{2})\b",
        text
    )
    for m in p3:
        try:
            day = int(m.group(1))
            month = int(m.group(2))
            yr_str = m.group(3)
            yr = int(yr_str) if len(yr_str) == 4 else 2000 + int(yr_str)
            if 1 <= month <= 12 and 1 <= day <= 31:
                found_dates.append(datetime(yr, month, day))
        except (ValueError, OverflowError):
            pass

    # 4. Matches: "2026-08-15"
    p4 = re.finditer(
        r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b",
        text
    )
    for m in p4:
        try:
            yr = int(m.group(1))
            month = int(m.group(2))
            day = int(m.group(3))
            if 1 <= month <= 12 and 1 <= day <= 31:
                found_dates.append(datetime(yr, month, day))
        except (ValueError, OverflowError):
            pass

    return found_dates


def check_is_expired_event_or_registration(subject: str, sender: str, body: str) -> tuple[bool, str]:
    """
    Checks if an email is an event, workshop, webinar, hackathon, or registration email
    whose event/registration date has already passed.
    Returns: (is_expired, explanation)
    """
    full_text = f"{subject}\n{body[:3000]}"

    # Exclude official academic examination circulars from auto-trashing
    if ACADEMIC_EXAM_EXCLUSION_REGEX.search(subject):
        return False, ""

    # Must match event/registration/deadline keywords
    if not EVENT_REGISTRATION_REGEX.search(full_text):
        return False, ""

    # Extract all mentioned dates
    dates = extract_dates_from_text(full_text)
    if not dates:
        return False, ""

    # Compare the latest date found in the email with today
    latest_event_date = max(dates)
    now = datetime.now()

    # If the latest event/registration date is strictly before today
    if latest_event_date.date() < now.date():
        formatted_date = latest_event_date.strftime("%d %b %Y")
        return True, f"Event/Registration deadline passed on {formatted_date}"

    return False, ""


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
        raw = r.json().get("response", "").strip().upper()
        for word in raw.split():
            if word.strip(".,!?") in VALID_LABELS:
                return word.strip(".,!?")
    except Exception as e:
        logger.error(f"model:{model} error: {e}")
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
    futures = {_LLM_POOL.submit(_call_model, m, prompt): m for m in MODELS}
    if True:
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


def apply_action(mail_conn, num: bytes, msg, label: str, sender: str, subject: str = "", body: str = "") -> tuple[str, bool]:
    """Returns (description, kept_in_inbox). Handles IMAP socket resets & SSL BAD_LENGTH safely."""
    age_days = get_email_age_days(msg)
    is_old   = age_days > 90
    priority = is_priority_sender(sender)

    # Extract subject & body if not supplied
    if not subject:
        subject = decode_header_value(msg.get("subject", "") or "(no subject)")
    if not body:
        body = extract_body(msg)

    # Check if event/registration/deadline date has already passed
    is_expired_event, expired_reason = check_is_expired_event_or_registration(subject, sender, body)

    active_conn = mail_conn

    def _exec_imap(cmd, *args):
        nonlocal active_conn
        try:
            getattr(active_conn, cmd)(*args)
            return True
        except Exception:
            try:
                # Re-create brand new SSL socket connection to clear stale/corrupt SSL buffer
                active_conn = connect_imap_fresh()
                getattr(active_conn, cmd)(*args)
                return True
            except Exception as e:
                logger.error(f"IMAP exec error: {e}")
                return False

    def trash():
        if not _exec_imap("copy", num, "[Gmail]/Trash"):
            logger.warning(f"IMAP copy to Trash failed for message {num}")
        if not _exec_imap("store", num, "+FLAGS", "\\Deleted"):
            logger.warning(f"IMAP store Deleted flag failed for message {num}")

    def archive():
        if not _exec_imap("copy", num, "[Gmail]/All Mail"):
            logger.warning(f"IMAP copy to All Mail failed for message {num}")
        if not _exec_imap("store", num, "+FLAGS", "\\Deleted"):
            logger.warning(f"IMAP store Deleted flag failed for message {num}")

    # Priority 1: If event/registration date has already passed -> Auto-trash!
    if is_expired_event:
        trash()
        return f"Trashed ({expired_reason})", False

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


# ── Classify worker ───────────────────────────────────────────────────────────

def classify_worker(item: dict) -> dict:
    t0 = time.perf_counter()
    label, source = classify_email(item["subject"], item["sender"], item["body"])
    elapsed = time.perf_counter() - t0
    return {**item, "label": label, "source": source, "elapsed": elapsed}