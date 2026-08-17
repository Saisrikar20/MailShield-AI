import os
import json
import logging
import math
import re
import shutil
from collections import Counter

logger = logging.getLogger('mailshield')

VECTOR_STORE_PATH = os.path.join(os.path.dirname(__file__), "mail_vector_store.json")


def _tokenize(text: str) -> list[str]:
    """Tokenize and normalize text for lightweight term-frequency vector calculation."""
    return re.findall(r"\b\w+\b", text.lower())


def _cosine_similarity(vec1: dict[str, float], vec2: dict[str, float]) -> float:
    """Calculate cosine similarity between two sparse term-frequency vector dictionaries."""
    intersection = set(vec1.keys()) & set(vec2.keys())
    numerator = sum(vec1[x] * vec2[x] for x in intersection)

    sum1 = sum(v ** 2 for v in vec1.values())
    sum2 = sum(v ** 2 for v in vec2.values())
    denominator = math.sqrt(sum1) * math.sqrt(sum2)

    if not denominator:
        return 0.0
    return numerator / denominator


class MailRAGEngine:
    """Local Retrieval-Augmented Generation (RAG) & Few-Shot Interest Training Engine."""

    def __init__(self, store_path: str = VECTOR_STORE_PATH):
        self.store_path = store_path
        self.documents: list[dict] = []
        self.load_store()

    def load_store(self):
        """Load vector store documents from local disk with backup recovery."""
        if os.path.exists(self.store_path):
            try:
                with open(self.store_path, "r", encoding="utf-8") as f:
                    self.documents = json.load(f)
                logger.info(f'RAG store loaded: {len(self.documents)} documents')
            except Exception as e:
                logger.warning(f'RAG store corrupted, attempting backup recovery: {e}')
                backup_path = self.store_path + '.bak'
                if os.path.exists(backup_path):
                    try:
                        with open(backup_path, "r", encoding="utf-8") as f:
                            self.documents = json.load(f)
                        logger.info(f'RAG store recovered from backup: {len(self.documents)} documents')
                        return
                    except Exception:
                        pass
                self.documents = []
        else:
            self.documents = []

    def save_store(self):
        """Persist vector store documents to local disk with atomic write and backup."""
        try:
            # Create backup of existing store before overwriting
            if os.path.exists(self.store_path):
                shutil.copy2(self.store_path, self.store_path + '.bak')
            tmp_path = self.store_path + '.tmp'
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.documents, f, indent=2)
            shutil.move(tmp_path, self.store_path)
        except Exception as e:
            logger.error(f'RAG store save error: {e}')



    def index_email(self, email_id: int | str, subject: str, sender: str, body: str, label: str, is_golden: bool = False, auto_save: bool = True):
        """Index a scanned email into the RAG vector store."""
        full_text = f"{subject} {sender} {body[:600]}"
        tokens = Counter(_tokenize(full_text))

        # Check if email already exists in store
        doc = next((d for d in self.documents if str(d.get("email_id")) == str(email_id)), None)
        if doc:
            doc["label"] = label
            doc["is_golden"] = is_golden or doc.get("is_golden", False)
            doc["tokens"] = tokens
        else:
            doc = {
                "email_id": email_id,
                "subject": subject,
                "sender": sender,
                "body_snippet": body[:300],
                "label": label,
                "is_golden": is_golden,
                "tokens": tokens,
            }
            self.documents.append(doc)

        if auto_save:
            self.save_store()

    def teach_model(self, email_id: int | str, subject: str, sender: str, body: str, corrected_label: str):
        """Save a explicit user re-classification as a high-priority Golden Example."""
        self.index_email(email_id, subject, sender, body, corrected_label, is_golden=True)

    def retrieve_similar_examples(self, subject: str, sender: str, body: str, k: int = 3) -> list[dict]:
        """Retrieve top-K most semantically similar historical emails from RAG store."""
        if not self.documents:
            return []

        query_text = f"{subject} {sender} {body[:600]}"
        query_tokens = Counter(_tokenize(query_text))

        scored: list[tuple[float, dict]] = []
        for doc in self.documents:
            doc_tokens = doc.get("tokens", Counter(_tokenize(f"{doc['subject']} {doc['sender']} {doc['body_snippet']}")))
            sim = _cosine_similarity(query_tokens, doc_tokens)

            # Boost similarity weight for explicit user golden training feedback
            if doc.get("is_golden"):
                sim *= 1.5

            if sim > 0.05:
                scored.append((sim, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:k]]

    def format_rag_prompt_context(self, subject: str, sender: str, body: str, k: int = 3) -> str:
        """Format retrieved RAG examples into few-shot context for LLM prompt."""
        matches = self.retrieve_similar_examples(subject, sender, body, k=k)
        if not matches:
            return ""

        context_lines = ["\nHistorical Examples from Sai's Past Categorizations & Explicit Feedback:"]
        for idx, m in enumerate(matches, 1):
            golden_tag = " (Explicit User Correction)" if m.get("is_golden") else ""
            context_lines.append(
                f"- Example {idx}: Subject: \"{m['subject']}\" | Sender: \"{m['sender']}\" => Category: {m['label']}{golden_tag}"
            )

        context_lines.append("Use the examples above to guide your judgment for similar subjects/senders.\n")
        return "\n".join(context_lines)

    def search_inbox(self, query: str, emails_list: list[dict] = None, k: int = 15) -> list[dict]:
        """Perform semantic RAG vector search across stored documents and session emails."""
        target_list = emails_list if (emails_list and len(emails_list) > 0) else self.documents

        if not target_list:
            return []

        normalized_list = []
        for e in target_list:
            item = {
                "id": e.get("id") or e.get("email_id"),
                "subject": e.get("subject", ""),
                "sender": e.get("sender", ""),
                "label": e.get("label", "NORMAL"),
                "source": "user_taught_rag" if e.get("is_golden") else "ollama_rag",
                "action": e.get("action", "Indexed in RAG"),
                "timestamp": e.get("timestamp", "RAG Store"),
                "body_snippet": e.get("body_snippet", ""),
            }
            normalized_list.append(item)

        if not query.strip():
            return normalized_list

        query_tokens = Counter(_tokenize(query))
        scored = []
        for e in normalized_list:
            full = f"{e.get('subject', '')} {e.get('sender', '')} {e.get('body_snippet', '')}"
            tokens = Counter(_tokenize(full))
            sim = _cosine_similarity(query_tokens, tokens)

            if e.get("source") == "user_taught_rag":
                sim *= 1.5

            if sim > 0.01:
                scored.append((sim, e))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:k]]


# Global RAG Engine Singleton
rag_engine = MailRAGEngine()
