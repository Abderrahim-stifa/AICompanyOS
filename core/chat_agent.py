"""Small local command agent for chat-style operation of AICompanyOS."""
from __future__ import annotations

import re
from typing import Any

from core.autopilot import run_autopilot
from core.permissions import check


CREATE_WORDS = ("أنشئ", "أضف", "سجل", "اضف", "create", "add")
SEARCH_WORDS = ("ابحث", "بحث", "اعثر", "search", "find")
LIST_WORDS = ("اعرض", "عرض", "قائمة", "list", "show")
EXECUTE_WORDS = ("نفذ", "نفذ لي", "execute", "run")


def _normalized(text: str) -> str:
    return " ".join((text or "").strip().split()).casefold()


def _extract_title(text: str) -> str:
    cleaned = re.sub(
        r"^(?:الرجاء\s+|من فضلك\s+|please\s+|"
        r"(?:أنشئ|أضف|سجل|اضف|create|add)\s+)",
        "",
        text.strip(),
        flags=re.I,
    )
    cleaned = re.sub(
        r"^(?:لي\s+|لنا\s+)?(?:مهمة|مشروع|عميل|task|project|client)\s*[:\-]?\s*",
        "",
        cleaned,
        flags=re.I,
    )
    return cleaned[:200].strip()


def _contains(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def _searchable(text: str) -> str:
    """Loose local text matching, including common Arabic definite articles."""
    result = " ".join(str(text or "").strip().casefold().split())
    return " ".join(
        word[2:] if word.startswith("ال") and len(word) > 3 else word
        for word in result.split()
    )


def _clean_search_query(text: str) -> str:
    """Remove possessive pronoun fragments left after Arabic command words."""
    words = []
    for word in text.split():
        if len(word) == 1 and word in ("ي", "نا", "ها", "هم", "ك"):
            continue
        if word.endswith("ي") and len(word) > 2:
            word = word[:-1]
        if word:
            words.append(word)
    return " ".join(words).strip()


def run_chat_command(company, text: str, actor: str = "system") -> dict[str, Any]:
    """Execute a small, bounded set of local commands; never searches externally."""
    original = " ".join((text or "").split())
    normalized = _normalized(original)
    if len(original) < 3:
        raise ValueError("اكتب أمراً أو سؤالاً أوضح.")

    if _contains(normalized, SEARCH_WORDS) or _contains(normalized, LIST_WORDS):
        if "عميل" in normalized or "client" in normalized:
            check("clients.read")
            query = re.sub(
                r"(ابحث|اعثر|بحث|اعرض|قائمة|search|find|list|show|عن|حول|عميل|clients?)",
                " ",
                normalized,
                flags=re.I,
            ).strip()
            rows = [
                row for row in company.db.list_clients()
                if not query or query in " ".join(
                    str(row.get(key) or "") for key in ("name", "email", "phone")
                ).casefold()
            ]
            return {"intent": "search_clients", "rows": rows[:20],
                    "summary": f"وجدت {len(rows)} عميلًا مطابقًا."}

        if "مشروع" in normalized or "project" in normalized:
            check("projects.read")
            query = re.sub(
                r"(ابحث|اعثر|بحث|اعرض|قائمة|search|find|list|show|عن|حول|مشروع|projects?)",
                " ",
                normalized,
                flags=re.I,
            ).strip()
            rows = [
                row for row in company.db.list_projects()
                if not query or query in " ".join(
                    str(row.get(key) or "") for key in ("name", "client_name", "status")
                ).casefold()
            ]
            return {"intent": "search_projects", "rows": rows[:20],
                    "summary": f"وجدت {len(rows)} مشروعًا مطابقًا."}

        check("tasks.read")
        query = re.sub(
            r"(ابحث|اعثر|بحث|اعرض|قائمة|search|find|list|show|عن|حول|مهمة|مهام|tasks?)",
            " ",
            normalized,
            flags=re.I,
        ).strip()
        query = _clean_search_query(query)
        rows = [
            row for row in company.db.list_tasks()
            if not query or _searchable(query) in _searchable(" ".join(
                str(row.get(key) or "") for key in ("title", "description", "category", "status")
            ))
        ]
        return {"intent": "search_tasks", "rows": rows[:20],
                "summary": f"وجدت {len(rows)} مهمة مطابقة."}

    if _contains(normalized, CREATE_WORDS):
        title = _extract_title(original)
        if not title:
            raise ValueError("حدد اسم العميل أو المشروع أو المهمة.")

        if "عميل" in normalized or "client" in normalized:
            row = company.add_client({"name": title, "email": "", "phone": ""},
                                     user_name=actor)
            return {"intent": "create_client", "row": row,
                    "summary": f"تمت إضافة العميل «{row['name']}»."}

        if "مشروع" in normalized or "project" in normalized:
            row = company.add_project(
                {"name": title, "status": "new", "currency": company.settings.default_currency},
                user_name=actor,
            )
            return {"intent": "create_project", "row": row,
                    "summary": f"تم إنشاء المشروع «{row['name']}»."}

        if "مهمة" in normalized or "task" in normalized:
            row = company.add_task_analyzed(
                {"title": title, "description": title,
                 "source": "chat", "currency": company.settings.default_currency},
                user_name=actor,
            )
            return {"intent": "create_task", "row": row,
                    "summary": f"تم إنشاء المهمة «{row['title']}»."}

    if _contains(normalized, EXECUTE_WORDS):
        result = run_autopilot(company, original, actor=actor)
        return {"intent": "execute_request", "result": result,
                "summary": "نفذت المسار المحلي وأنشأت المشروع والمهام والمسودات المتاحة للمراجعة."}

    result = run_autopilot(company, original, actor=actor)
    return {"intent": "execute_request", "result": result,
            "summary": "جهزت لك مشروعاً وخطة ومهام ومسودات أولية آمنة للمراجعة."}
