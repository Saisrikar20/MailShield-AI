# MailShield AI

**Smart Inbox Classifier & Retrieval-Augmented Inbox Manager**

MailShield AI is a privacy-first, fully offline email triage system that automatically classifies, prioritizes, and manages inbox content using a local large language model ensemble and a custom retrieval-augmented generation (RAG) engine. It is designed for academic and enterprise environments where important communications are frequently obscured by high email volume.

[![Status](https://img.shields.io/badge/status-production--ready-brightgreen)](#)
[![Privacy](https://img.shields.io/badge/data%20processing-100%25%20local-blue)](#)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](#)
[![Docker](https://img.shields.io/badge/docker-ready-2496ED)](#)
[![License](https://img.shields.io/badge/license-MIT-lightgrey)](#)

---

## Table of Contents

1. [Overview](#overview)
2. [Key Features](#key-features)
3. [System Architecture](#system-architecture)
4. [Design System](#design-system)
5. [Installation & Setup](#installation--setup)
6. [Docker Deployment](#docker-deployment)
7. [Automated Testing](#automated-testing)
8. [Configuration](#configuration)
9. [API Reference](#api-reference)
10. [Security & Privacy](#security--privacy)
11. [License](#license)

---

## Overview

Email inboxes in academic settings frequently contain time-sensitive, high-value content — examination timetables, grade releases, hall ticket distributions, attendance notices, and internship or placement communications — interspersed with low-priority club circulars, marketing content, and spam. MailShield AI addresses this by running an autonomous classification and action pipeline entirely on local infrastructure, without transmitting email content to any third-party cloud service.

The system integrates:

- Parallel local model inference via Ollama (`phi3:latest`, `mistral:latest`)
- A lightweight, local vector-based RAG engine for historical context retrieval
- An interactive feedback loop for continuous model correction
- Automated IMAP-based inbox actions (preservation, archiving, deletion)
- Expired event & registration deadline detection with automatic cleanup
- Real-time Telegram notifications for high-priority items
- A web-based dashboard for inbox review and manual classification override

---

## Key Features

| Capability | Description |
|---|---|
| Ensemble Classification | Two local language models evaluate each email concurrently, improving classification reliability over single-model inference |
| Safety Consensus Protocol | Emails from designated priority senders or institutional domains are automatically escalated to `IMPORTANT`, minimizing the risk of missed critical communications |
| Expired Event Cleanup | Extracts registration/webinar/hackathon deadline dates from email bodies and automatically trashes expired event circulars |
| Local Vector RAG | Cosine-similarity retrieval over a self-contained JSON vector store, removing the need for an external vector database |
| Golden Demonstration Feedback | User-corrected classifications are stored with elevated retrieval weighting, allowing the system to adapt to user preference over time |
| IMAP Fault Tolerance | A multi-layer socket recovery protocol handles connection resets common during extended IMAP sessions |
| Live Scan Streaming | Server-sent events provide real-time visibility into scan progress and classification results |
| Telegram Integration | Optional push notifications for high-priority emails, including direct links to the source message |

---

## System Architecture

```
                     Unread Email Arrives in Gmail Inbox
                                    │
                                    ▼
                  ┌──────────────────────────────────┐
                  │  IMAP SSL Header Fetch & Parsing  │
                  └────────────────┬─────────────────┘
                                   │
                                   ▼
                  ┌──────────────────────────────────┐
                  │  Whitelist & Rule-Based Matching  │───▶ Priority Sender Match
                  └────────────────┬─────────────────┘             │
                                   │                                │
                                   ▼                                │
                  ┌──────────────────────────────────┐              │
                  │   Local Vector RAG Context Fetch  │              │
                  └────────────────┬─────────────────┘              │
                                   │                                │
                                   ▼                                │
                  ┌──────────────────────────────────┐              │
                  │  Concurrent Ollama Model Voting   │◀─────────────┘
                  │   (phi3:latest + mistral:latest)  │
                  └────────────────┬─────────────────┘
                                   │
                                   ▼
                  ┌──────────────────────────────────┐
                  │   Consensus & Escalation Logic    │
                  └────────────────┬─────────────────┘
                                   │
                                   ▼
                  ┌──────────────────────────────────┐
                  │  IMAP Action Execution & Alerting │
                  │  (Inbox / Archive / Trash / Push) │
                  └──────────────────────────────────┘
```

---

## Installation & Setup

### Prerequisites

- Python 3.10 or later
- [Ollama](https://ollama.com) installed locally with `phi3` and `mistral` pulled:
  ```bash
  ollama pull phi3:latest
  ollama pull mistral:latest
  ```
- A Gmail account with a 16-character [Google App Password](https://myaccount.google.com/apppasswords)

### Quickstart

```bash
# 1. Clone the repository
git clone https://github.com/Saisrikar20/MailShield-AI.git
cd MailShield-AI

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
cp .env.example .env
# Edit .env with your credentials

# 4. Launch the web server
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```

Open **[http://localhost:8000](http://localhost:8000)** in your browser.

---

## Docker Deployment

```bash
# Build the production Docker image
docker build -t mailshield-ai .

# Run container with environment file
docker run -d --name mailshield -p 8000:8000 --env-file .env mailshield-ai
```

---

## Automated Testing

MailShield AI includes a full test suite covering date parsing, RAG vector similarity, hard rules, and API endpoints:

```bash
pytest -v tests/
```

---

## Configuration

Copy `.env.example` to `.env`:

```env
GMAIL_USER=your_email@gmail.com
GMAIL_APP_PASS=your_16_char_app_password
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
MAILSHIELD_API_KEY=
HOST=127.0.0.1
PORT=8000
```

Credentials are read exclusively from environment variables and are excluded from version control via `.gitignore`.

---

## API Reference

### System & Health

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Service health check and uptime probe |
| `GET` | `/api/stats` | Returns system metrics, active models, and Telegram status |
| `GET` | `/api/config` | Returns whitelist, profile context, and active settings |
| `POST` | `/api/config/profile` | Updates the active student/user profile context |
| `POST` | `/api/config/telegram` | Enables or disables Telegram notifications |
| `GET` | `/api/ollama/models` | Lists installed local Ollama models |
| `POST` | `/api/config/models` | Configures which models participate in voting |

### Inbox & RAG Engine

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/emails` | Returns processed email history with optional filtering |
| `POST` | `/api/test-classify` | Runs classification on sample text without modifying the mailbox |
| `POST` | `/api/teach` | Records a manual re-classification as a golden RAG example |
| `POST` | `/api/rag/search` | Performs semantic search across historical email data |
| `GET` | `/api/scan/stream` | Streams live scan progress via server-sent events |

---

## Security & Privacy

- **100% Local Inference**: All model inference is performed locally through Ollama; email content is never transmitted to a third-party API.
- **Security Headers**: Standard OWASP headers enforced (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Content-Security-Policy`).
- **Secret Isolation**: Credentials are managed exclusively through environment variables and protected by `.gitignore`.
- **Sanitized Public Repository**: Contains zero hardcoded credentials or personal student records.

---

## License

Distributed under the MIT License. See [LICENSE](LICENSE) for details.
