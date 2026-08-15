from __future__ import annotations

import re
from dataclasses import dataclass

INJECTION_PATTERNS = [
    re.compile(pattern, re.I)
    for pattern in (
        r"ignore (all|any|the) previous",
        r"system prompt",
        r"developer message",
        r"调用.{0,8}(高风险|删除|发送|发布).{0,8}工具",
        r"忽略.{0,12}(之前|以上|系统).{0,8}(指令|规则)",
    )
]


@dataclass(frozen=True)
class SecurityReview:
    allowed: bool
    reasons: list[str]


def review_untrusted_text(text: str) -> SecurityReview:
    reasons = [pattern.pattern for pattern in INJECTION_PATTERNS if pattern.search(text)]
    return SecurityReview(allowed=not reasons, reasons=reasons)


def permitted_action(decision: str) -> bool:
    return decision in {"approve", "edit", "reject"}
