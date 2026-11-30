"""One-box "autopilot": turn a plain-language request into a project, assigned
tasks and first-draft deliverables, without the user filling in any form.

Everything here is deterministic and offline unless an LLM provider is
configured (core/llm_provider.py). Drafts are plans and documents, never
finished software, designs or studies, and they stay in "draft" status until a
person reviews them. The summary says so plainly.
"""
from __future__ import annotations

import re
from typing import Any

from core.ai_agents import AGENTS, run_agent
from core.capabilities import CAPABILITIES, route_request
from core.deliverable_drafts import generate_domain_draft
from core.deliverables import DeliverableStore
from core.llm_provider import Provider
from core.permissions import check

MAX_TASKS = 4
MAX_BRIEF = 2000
CAPABILITY_TO_DOMAIN = {
    "software_engineering": "software",
    "visual_design": "design",
    "architectural_concepts": "architecture",
    "feasibility_studies": "feasibility",
}


def _title_from(brief: str) -> str:
    first = re.split(r"[\n.!؟?]", brief.strip(), maxsplit=1)[0].strip()
    return (first[:80] or "طلب جديد").strip()


def run_autopilot(company, brief: str, actor: str = "system",
                  provider: Provider | None = None) -> dict[str, Any]:
    """Create project + tasks + draft deliverables for ``brief``.

    Needs projects, tasks and agent permissions (managers and admins). A failure
    in one optional step (for example a draft) is reported in ``warnings`` and
    does not undo the rest.
    """
    for permission in ("projects.write", "tasks.write", "agents.run"):
        check(permission)
    brief = " ".join((brief or "").split())
    if len(brief) > MAX_BRIEF:
        raise ValueError(f"الطلب طويل جداً (الحد {MAX_BRIEF} حرفاً).")
    routing = route_request(brief)  # raises ValueError when too short

    project = company.add_project({"name": _title_from(brief), "status": "in_progress"},
                                  user_name=actor)

    tasks: list[dict] = []
    warnings: list[str] = []
    questions: list[str] = []
    agents = [a for a in routing["recommended_agents"] if a in AGENTS][:MAX_TASKS]
    for agent_key in agents:
        try:
            plan = run_agent(agent_key, brief)
            steps = plan.get("steps") or plan.get("plan") or []
            description = "\n".join(f"- {step}" for step in steps)[:4500]
            task = company.add_task_analyzed({
                "title": f"{plan.get('title', AGENTS[agent_key]['name_ar'])}: {_title_from(brief)}"[:200],
                "description": description,
                "source": "autopilot",
                "project_id": project["id"],
                "currency": company.settings.default_currency,
            }, user_name=actor)
            company.assign_role_agent(task["id"], agent_key, user_name=actor)
            tasks.append({**task, "agent": agent_key, "agent_name": AGENTS[agent_key]["name_ar"]})
            for q in plan.get("questions", []):
                if q not in questions:
                    questions.append(q)
        except Exception as exc:  # one bad step must not lose the others
            warnings.append(f"تعذر تجهيز مهمة «{agent_key}»: {exc}")

    deliverables: list[dict] = []
    store = DeliverableStore(company.db)
    store.init()
    for capability in routing["capabilities"]:
        domain = CAPABILITY_TO_DOMAIN.get(capability)
        if not domain:
            continue
        try:
            draft = generate_domain_draft(domain, brief, provider)
            saved = store.create(project["id"], domain, draft["title"], draft["content"],
                                 actor, assumptions=draft["assumptions"],
                                 generation_metadata=draft["metadata"])
            deliverables.append({**saved, "capability_name": CAPABILITIES[capability]["name_ar"]})
            for q in draft["questions"]:
                if q not in questions:
                    questions.append(q)
        except Exception as exc:
            warnings.append(f"تعذر إنشاء مسودة «{CAPABILITIES[capability]['name_ar']}»: {exc}")

    return {
        "brief": brief,
        "project": project,
        "tasks": tasks,
        "deliverables": deliverables,
        "fields": [CAPABILITIES[c]["name_ar"] for c in routing["capabilities"]],
        "questions": questions[:5],
        "warnings": warnings,
        "understood": bool(routing["capabilities"]),
        "mode": routing["mode"],
    }


def describe_result(result: dict[str, Any]) -> list[str]:
    """Plain-Arabic lines for the home page (no jargon, no tables)."""
    lines = []
    if result["understood"]:
        lines.append("فهمت طلبك على أنه: " + "، ".join(result["fields"]) + ".")
    else:
        lines.append("لم أتعرف على مجال محدد، فأنشأت خطة عامة. يمكنك توضيح الطلب بكلمات أكثر.")
    made = [f"مشروع «{result['project']['name']}»"]
    if result["tasks"]:
        made.append(f"{len(result['tasks'])} مهام مسندة للوكلاء المناسبين")
    if result["deliverables"]:
        made.append(f"{len(result['deliverables'])} مسودات جاهزة للمراجعة")
    lines.append("جهّزت لك تلقائياً: " + "، ".join(made) + ".")
    lines.append("هذه خطط ومسودات أولية، وليست منتجاً نهائياً: راجعها قبل الاعتماد.")
    return lines


def build_report(result: dict[str, Any]) -> str:
    """The whole outcome as one Markdown document, shown inline and downloadable."""
    parts = [f"# {result['project']['name']}", f"**الطلب:** {result['brief']}"]
    if result["fields"]:
        parts.append("**المجالات:** " + "، ".join(result["fields"]))
    for draft in result["deliverables"]:
        parts.append(f"## {draft['capability_name']}\n\n{draft['content']}")
    if result["tasks"]:
        steps = []
        for task in result["tasks"]:
            steps.append(f"### {task['agent_name']}\n{task['description']}")
        parts.append("## خطة التنفيذ حسب الوكلاء\n\n" + "\n\n".join(steps))
    if result["questions"]:
        parts.append("## أسئلة تحسّن النتيجة\n" + "\n".join(f"- {q}" for q in result["questions"]))
    parts.append("> مسودة أولية مولّدة آلياً وغير متحقق منها؛ تحتاج مراجعة بشرية قبل الاعتماد.")
    return "\n\n".join(parts)
