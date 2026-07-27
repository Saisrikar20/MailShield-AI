# MailShield AI

**Smart Inbox Classifier & Retrieval-Augmented Inbox Manager**

MailShield AI is a privacy-first, fully offline email triage system that automatically classifies, prioritizes, and manages inbox content using a local large language model ensemble and a custom retrieval-augmented generation (RAG) engine. It is designed for academic and enterprise environments where important communications are frequently obscured by high email volume.

[![Status](https://img.shields.io/badge/status-active-brightgreen)](#)
[![Privacy](https://img.shields.io/badge/data%20processing-100%25%20local-blue)](#)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](#)
[![License](https://img.shields.io/badge/license-MIT-lightgrey)](#)

---

## Table of Contents

1. [Overview](#overview)
2. [Key Features](#key-features)
3. [System Architecture](#system-architecture)
4. [Design System](#design-system)
5. [Installation](#installation)
6. [Configuration](#configuration)
7. [API Reference](#api-reference)
8. [Security & Privacy](#security--privacy)
9. [Credits](#credits)
10. [License](#license)

---

## Overview

Email inboxes in academic settings frequently contain time-sensitive, high-value content — examination timetables, grade releases, hall ticket distributions, attendance notices, and internship or placement communications — interspersed with low-priority club circulars, marketing content, and spam. MailShield AI addresses this by running an autonomous classification and action pipeline entirely on local infrastructure, without transmitting email content to any third-party cloud service.

The system integrates:

- Parallel local model inference via Ollama (`phi3:latest`, `mistral:latest`)
- A lightweight, local vector-based RAG engine for historical context retrieval
- An interactive feedback loop for continuous model correction
- Automated IMAP-based inbox actions (preservation, archiving, deletion)
- Real-time Telegram notifications for high-priority items
- A web-based dashboard for inbox review and manual classification override

---

## Key Features

| Capability | Description |
|---|---|
| Ensemble Classification | Two local language models evaluate each email concurrently, improving classification reliability over single-model inference |
| Safety Consensus Protocol | Emails from designated priority senders or institutional domains are automatically escalated to `IMPORTANT`, minimizing the risk of missed critical communications |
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
                  └──────────────────────────────────┘
```

### Classification Pipeline Notes

When the two models disagree on a classification, the system applies domain and whitelist context before finalizing a verdict. Emails from recognized institutional domains are never downgraded, which is intended to eliminate false negatives on critical academic and career-related correspondence.

---

## Design System

The web dashboard follows a restrained, monochromatic interface language intended to match the visual standards of contemporary productivity software.

| Token | Value | Application |
|---|---|---|
| Canvas Background | `#09090B` | Page background |
| Surface Element | `#111113` | Sidebar, top bar, log panels |
| Card Surface | `#18181B` | Email list items, configuration panels |
| Border | `rgba(255,255,255,0.07)` | Card and panel outlines |
| Primary Text | `#FAFAFA` | Headings and subject lines |
| Secondary Text | `#A1A1AA` | Sender metadata |
| Muted Text | `#71717A` | Timestamps and status labels |
| Important | `#EF4444` | High-priority classification |
| Normal | `#F59E0B` | Standard classification |
| Low | `#3B82F6` | Informational classification |
| Spam | `#6B7280` | Promotional or unsolicited content |

Typography is set in Inter / system-ui for interface text and JetBrains Mono for model identifiers and log output.

---

## Installation

### Prerequisites

- Python 3.10 or later
- [Ollama](https://ollama.com) installed locally with `phi3` and `mistral` pulled
- A Gmail account with an [App Password](https://myaccount.google.com/apppasswords) generated
- Optional: a Telegram bot token, for push notifications

### Setup

```bash
git clone https://github.com/Saisrikar20/MailShield-AI.git
cd MailShield-AI
pip install -r requirements.txt
ollama pull phi3
ollama pull mistral
```

---

## Configuration

Create a `.env` file in the project root:

```env
GMAIL_USER=your_email@gmail.com
GMAIL_APP_PASS=your_app_password
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

Credentials are read exclusively from environment variables and are excluded from version control via `.gitignore`. No credentials or personal data are stored in the source repository.

### Running the Application

```bash
python app.py
```

Once running, open the dashboard in a browser and initiate a scan to begin live classification.

---

## API Reference

### Configuration & Models

| Method | Endpoint | Description |
|---|---|---|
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

- All model inference is performed locally through Ollama; email content is never transmitted to a third-party API.
- Credentials are managed exclusively through environment variables and are not committed to version control.
- The public repository contains no hardcoded secrets or personal user data.

---

System architecture, the RAG engine, model ensemble and consensus logic, IMAP resilience layer, and Telegram integration were designed and implemented as part of this project. The UI was built with AI assistance.

---

## License

Distributed under the MIT License. See [LICENSE](LICENSE) for details.
