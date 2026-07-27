# 🛡️ MailShield AI — Smart Inbox Classifier & RAG Manager

> **Created & Developed by [Sai Srikar](https://github.com/saisrikar) — Lead Full-Stack Frontend & Backend Engineer**

**MailShield AI** is an enterprise-grade, privacy-focused email classification engine and inbox manager powered by local Ollama LLMs (`phi3`, `mistral`), Retrieval-Augmented Generation (RAG), and real-time Telegram bot alerts.

Designed with modern **Linear & Apple Human Interface Design** principles, MailShield AI evaluates unread emails, streams classification metrics over Server-Sent Events (SSE), archives low-priority content via IMAP SSL, and continuously learns from user feedback using local vector embeddings.

---

## ✨ Features

- 🧠 **Parallel Model Voting (Ollama Ensemble)**: Concurrently runs `phi3:latest` and `mistral:latest` across multi-threaded workers with safety escalation consensus.
- 📚 **Mail RAG & Few-Shot Interest Training**: Computes local vector embeddings and retrieves top-3 past email examples to guide LLM judgment.
- 🎓 **Editable Profile Context**: Tailors classification prompts to specific academic departments, batch details, and active interests.
- 🤖 **Real-Time Telegram Bot Alerts**: Instant alerts for `IMPORTANT` academic, exam, or career emails directly to your mobile device.
- 🎨 **World-Class SaaS UI**: Apple & Linear-inspired design with a Monochromatic Zinc palette, responsive Grid Tiles View, Detailed List View, and custom Lucide SVG icons.
- ⚡ **Zero-Data Risk & 100% Privacy**: All LLM inferences, vector embeddings, and RAG operations run locally on your hardware.

---

## 🛠️ Architecture Overview

```
                          [ Incoming Unread Email ]
                                      │
                                      ▼
                   ┌──────────────────────────────────────┐
                   │    1. IMAP SSL Metadata Extraction   │
                   └──────────────────┬───────────────────┘
                                      │
                                      ▼
                   ┌──────────────────────────────────────┐
                   │    2. Local Vector Store (RAG)       │
                   │   Retrieves Top-3 Similar Emails     │
                   └──────────────────┬───────────────────┘
                                      │
                                      ▼
                   ┌──────────────────────────────────────┐
                   │   3. Parallel Ollama LLM Voting      │
                   │    (phi3:latest + mistral:latest)    │
                   └──────────────────┬───────────────────┘
                                      │
                                      ▼
                   ┌──────────────────────────────────────┐
                   │   4. IMAP Actions & Telegram Alerts  │
                   │   (Inbox / Archive / Trash + SSE UI) │
                   └──────────────────┬───────────────────┘
```

---

## 🚀 Quick Start

### 1. Prerequisites
- **Python 3.10+**
- **[Ollama](https://ollama.com/)** installed locally with `phi3` and `mistral` models pulled:
  ```bash
  ollama pull phi3:latest
  ollama pull mistral:latest
  ```

### 2. Configuration
Copy `.env.example` to `.env` or set your environment variables:
```bash
export GMAIL_USER="your_email@example.com"
export GMAIL_APP_PASS="your_app_password"
export TELEGRAM_BOT_TOKEN="your_telegram_bot_token"
export TELEGRAM_CHAT_ID="your_telegram_chat_id"
```

### 3. Installation & Launch
```bash
pip install fastapi uvicorn requests

# Launch MailShield AI server
python -m uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```
Open **[http://localhost:8000](http://localhost:8000)** in your browser.

---

## 👨‍💻 Credits & Author Information

**MailShield AI** was conceptualized, designed, and engineered from the ground up by:

- **Sai Srikar** — *Creator, Full-Stack Lead (Frontend UI/UX & Backend RAG Engine)*
  - Department: AI & Data Science (AI-DS), Honours in Cybersecurity
  - College: Rajalakshmi Engineering College (REC), Chennai
  - Focus Areas: Artificial Intelligence, LLM Fine-Tuning, Cybersecurity, Web Applications

---

## 📄 License
MIT License. Created by Sai Srikar.
