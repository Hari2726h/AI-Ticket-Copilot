"""PII Firewall. Redacts phone numbers, emails, and card numbers from the customer's message
before it ever reaches an LLM call - the model works with the minimum information needed to
classify the ticket, never the customer's actual contact or payment details. Same approach as
app/firewall.py's injected-markup detection: narrow, deterministic regex, no model call.

Deliberately does NOT attempt to redact names or physical addresses - those need real NER to
detect reliably without constant false positives (flagging half of ordinary English), a different
and much larger problem than this project's regex-based checks are built to solve.
"""
import re

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9.-]+")

# Indian mobile numbers: 10 digits starting 6-9, optional +91/91 prefix. Checked after CARD so a
# 16-digit card number isn't first chopped into a false-positive 10-digit "phone" match.
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)")

# Card numbers: 13-19 digits, optionally grouped in 4s with spaces or dashes (standard card
# formatting) - matched first so its digits are consumed before the phone pattern ever sees them.
CARD_PATTERN = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{1,7}\b")

REDACTION_PATTERNS = [("CARD", CARD_PATTERN), ("EMAIL", EMAIL_PATTERN), ("PHONE", PHONE_PATTERN)]


def redact_pii(text):
    """Returns (redacted_text, redactions). redactions is a list of (placeholder, original)
    pairs, in the order found, for restore_pii() to reverse for human-facing display later."""
    redactions = []
    redacted = text

    for label, pattern in REDACTION_PATTERNS:
        def _replace(match, label=label):
            placeholder = f"[{label}_{len(redactions) + 1}]"
            redactions.append((placeholder, match.group(0)))
            return placeholder

        redacted = pattern.sub(_replace, redacted)

    return redacted, redactions


def restore_pii(text, redactions):
    """Reverses redact_pii() for human-facing display only (e.g. an agent's drafted reply) -
    never fed back into any LLM call."""
    restored = text
    for placeholder, original in redactions:
        restored = restored.replace(placeholder, original)
    return restored
