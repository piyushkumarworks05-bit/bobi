"""Optional AI-written summary of a VERIFIED briefing, held to the verified facts.

The model is given only the findings' text and facts (no rows, no customer identities). It returns
short paragraphs that each cite findings. A paragraph is kept only if every number in it appears in
the facts of the findings it cites, it cites real findings, and it contains no advice, cause or
prediction wording. The wording itself is not verified, and the screen says so.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..errors import EngineError
from . import words

MAX_PAYLOAD = 60_000
LABEL = (
    "Written by an AI model from the verified facts above. Every number was checked against those "
    "facts; the wording itself is not verified."
)
BANNED = re.compile(
    r"\b(you should|should|must|need to|needs to|recommend|advise|because|due to|caused|causes|"
    r"will|guarantee|certainly|definitely)\b",
    re.I,
)
SYSTEM = (
    "You write a short plain-language summary of a business briefing for a small-business owner. "
    "Use ONLY the findings in DATA. Quote numbers exactly as they appear in a finding's facts. Do "
    "not add numbers, causes, predictions or advice. Do not tell the reader what to do. Write at "
    "most 4 short paragraphs and list in 'cites' the ids of the findings each paragraph uses. "
    "Return JSON only."
)


class _Paragraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=700)
    cites: list[str] = Field(min_length=1, max_length=6)


class Narrative(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paragraphs: list[_Paragraph] = Field(min_length=1, max_length=4)


def _payload(briefing):
    return {
        "business": briefing["context"].get("business_name", ""),
        "goal": briefing["context"].get("goal", ""),
        "findings": [
            {"id": f["id"], "title": f["title"], "text": f["text"], "facts": f["facts"]}
            for f in briefing["findings"]
        ],
    }


def screen(parsed, findings):
    """Keep only paragraphs whose numbers all come from the findings they cite."""
    by_id = {f["id"]: f for f in findings}
    kept, withheld = [], []
    for p in parsed.paragraphs:
        reason = None
        if any(c not in by_id for c in p.cites):
            reason = "cites a finding that does not exist"
        elif BANNED.search(p.text):
            reason = "contains advice, cause or prediction wording"
        else:
            facts = {}
            for c in p.cites:
                for k, v in by_id[c]["facts"].items():
                    facts[f"{c}.{k}"] = v
            if not words.check_claim(p.text, facts):
                reason = "contains a number that is not in the cited facts"
        if reason:
            withheld.append({"text": p.text[:120], "reason": reason})
        else:
            kept.append({"text": p.text.strip(), "cites": list(dict.fromkeys(p.cites))})
    return kept, withheld


def write(briefing, provider):
    if briefing["verification"]["status"] != "VERIFIED":
        raise EngineError("A written summary is only offered for a VERIFIED briefing.")
    if not briefing["findings"]:
        raise EngineError("There are no findings to summarise.")
    data = _payload(briefing)
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps({"DATA": data}, ensure_ascii=False)},
    ]
    if len(json.dumps(messages).encode()) > MAX_PAYLOAD:
        raise EngineError("The briefing is too large to summarise.")
    text = provider.complete(messages, Narrative.model_json_schema())
    try:
        parsed = Narrative.model_validate_json(text)
    except (ValidationError, ValueError) as exc:
        raise EngineError(
            "The AI model's reply was not in the expected form; nothing was used."
        ) from exc
    kept, withheld = screen(parsed, briefing["findings"])
    return {
        "provider": provider.name,
        "model": provider.model,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "paragraphs": kept,
        "withheld": withheld,
        "label": LABEL,
        "sent_to_provider": "Finding titles, sentences and their figures only. No rows, no customer names.",
    }
