"""AICompanyOS dashboard (Arabic, right-to-left).

Run:  python -m streamlit run app.py
"""
from __future__ import annotations

import html
from datetime import datetime, timezone
import pandas as pd
import sqlite3
import plotly.express as px
import streamlit as st
import streamlit.components.v1 as components

from core import agents as agents_mod
from core.auth_context import CurrentUser
from core.auth import check_password, logout
from core import backup as backup_mod
from core import ai_agents as role_agents
from core.agent_center import build_agent_overview
from core.autopilot import build_report, describe_result, run_autopilot
from core.chat_agent import run_chat_command
from core.smart_agent import SmartTaskAnalyzer
from core.invoice import generate_invoice_html, generate_saved_invoice_html
from core.init_db import list_role_agents, load_ui_settings, save_ui_settings
from core.service import Company
from core.database import Database
from core.task_search import search_tasks
from core.ui_helpers import notify_and_refresh
from core.ui_theme import apply_custom_theme
from core.validator import CURRENCIES, PROJECT_STATUSES, TASK_STATUSES, ValidationError
from core.permissions import PermissionDenied, check as check_permission, has_permission
from pages.logs_page import show_logs_page
from pages.audit_page import show_audit_page

APP_VERSION = "0.5.0"

TASK_AR = {
    "found": "تم العثور عليها", "classified": "مصنّفة", "assigned": "مُسندة",
    "in_progress": "قيد التنفيذ", "done": "مكتملة", "rejected": "مرفوضة",
}
PROJECT_AR = {"new": "جديد", "in_progress": "قيد التنفيذ", "done": "مكتمل", "on_hold": "متوقف"}
AGENT_AR = {
    "manager": "المدير", "finder": "الباحث عن المهام", "classifier": "المصنِّف",
    "executor": "المنفِّذ", "accountant": "المحاسب",
}
KIND_AR = {"income": "دخل", "expense": "مصروف"}

RTL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;500;600;700;800&display=swap');

/* Layout-only rules live here. Color, contrast and controls are owned by
   core.ui_theme.apply_custom_theme so page rendering cannot override them. */
html, body, .stApp, [data-testid="stSidebar"],
[data-testid="stMarkdownContainer"], .stTextInput, .stTextArea,
.stSelectbox, .stNumberInput, .stRadio, .stAlert, .stDateInput,
.stMultiSelect, .stButton, .stDownloadButton {
    direction: rtl;
    text-align: right;
    font-family: 'Cairo', sans-serif;
}
.block-container {
    padding-top: 1.6rem;
    padding-bottom: 2.4rem;
    max-width: 1600px;
}
h1 { font-weight: 800; letter-spacing: -.4px; }

/* Shared brand banner follows the same emerald / ivory / brass palette. */
.brand-header {
    display: flex;
    align-items: center;
    gap: 12px;
    direction: ltr;
    margin: 0 0 8px;
    padding: 9px 16px;
    border: 1px solid #b38a45;
    border-radius: 14px;
    background: linear-gradient(110deg, #123f3a, #176b62);
    box-shadow: 0 8px 22px rgba(18,63,58,.16);
}
.brand-name {
    font-family: 'Cairo', sans-serif;
    font-weight: 800;
    font-size: clamp(1.35rem, 2.4vw, 1.85rem);
    color: #fffdf8;
    letter-spacing: -1px;
}
.brand-tagline {
    color: #e8eee6;
    font-size: .82rem;
    margin-top: -2px;
}
.brand-accent {
    height: 9px;
    border-radius: 5px;
    margin: 10px 0 22px;
    background-color: #123f3a;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='72' height='9' viewBox='0 0 72 9'%3E%3Cpath d='M0 4.5 4.5 0 9 4.5 4.5 9Z M18 4.5 22.5 0 27 4.5 22.5 9Z M36 4.5 40.5 0 45 4.5 40.5 9Z M54 4.5 58.5 0 63 4.5 58.5 9Z' fill='%23b38a45'/%3E%3Cpath d='M9 4.5H18 M27 4.5H36 M45 4.5H54' stroke='%234a9b91' stroke-width='1.5'/%3E%3C/svg%3E");
    background-repeat: repeat-x;
}
.sidebar-brand {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 4px 16px;
    border-bottom: 1px solid rgba(255,255,255,.25);
    margin-bottom: 14px;
}
.sidebar-brand-mark {
    width: 42px;
    height: 42px;
    border-radius: 12px;
    display: grid;
    place-items: center;
    background: #b38a45;
    font-size: 24px;
    font-weight: 800;
    color: #123f3a;
}
.sidebar-brand-name {
    font-size: 1.05rem;
    font-weight: 800;
    direction: ltr;
    text-align: left;
}
.sidebar-status {
    display: flex;
    align-items: center;
    gap: 8px;
    color: #d8e5dc;
    font-size: .82rem;
    margin-top: 2px;
}
.sidebar-status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #4a9b91;
}
</style>
"""


@st.cache_resource
def get_company() -> Company:
    return Company()


@st.cache_data(ttl=10)
def get_tasks(db_path: str) -> list[dict]:
    """Cache task reads briefly using the stable database path as the key."""
    return Database(db_path).list_tasks()


def invalidate_task_caches() -> None:
    """Clear task and dashboard snapshots immediately after task mutations."""
    get_tasks.clear()
    get_dashboard_data.clear()


@st.cache_data(ttl=30)
def get_dashboard_data(db_path: str) -> dict:
    """Cache dashboard reads briefly; use the path as a stable cache key."""
    db = Database(db_path)
    return {
        "clients": db.list_clients(),
        "projects": db.list_projects(),
        "tasks": db.list_tasks(),
        "summary": db.summary(),
    }


def can_view_dashboard_finances(role: str | None) -> bool:
    """Dashboard financial totals require the same permission as the finance page."""
    return has_permission(role, "finance.read")


def ar(mapping: dict, key: str) -> str:
    return mapping.get(key, key)


def table(rows: list[dict], columns: dict[str, str], maps: dict[str, dict] | None = None) -> None:
    """Show rows as a table with Arabic column names; `maps` translates coded values."""
    if not rows:
        st.info("لا توجد بيانات بعد.")
        return
    df = pd.DataFrame(rows)
    for col, mapping in (maps or {}).items():
        if col in df:
            df[col] = df[col].map(lambda v, m=mapping: ar(m, v))
    df = df[[c for c in columns if c in df]].rename(columns=columns)
    st.dataframe(df, width="stretch", hide_index=True)


def fail(exc: Exception) -> None:
    st.error(f"تعذّر الحفظ: {exc}")


# ----------------------------------------------------------------------------- pages

def _dashboard_details(db, role_overview) -> None:
    st.subheader("آخر التعديلات")
    recent_logs = db.list_system_logs(limit=10)
    if recent_logs:
        recent_frame = pd.DataFrame(recent_logs)
        display_columns = [column for column in
                           ("id", "action", "entity_type", "entity_id", "user_name", "created_at")
                           if column in recent_frame.columns]
        st.dataframe(recent_frame[display_columns], width="stretch", hide_index=True)
    else:
        st.info("لا توجد تعديلات مسجلة بعد.")

    st.subheader("نشاط الوكلاء السبعة")
    agent_counts = pd.DataFrame([
        {"الوكيل": item["name_ar"], "عدد المهام": item["task_count"]}
        for item in role_overview
    ])
    if not agent_counts.empty and int(agent_counts["عدد المهام"].sum()) > 0:
        agent_fig = px.bar(
            agent_counts,
            x="الوكيل",
            y="عدد المهام",
            title="المهام حسب الوكيل",
            text="عدد المهام",
        )
        agent_fig.update_traces(
            marker_color="#176b62",
            textposition="outside",
            cliponaxis=False,
        )
        agent_fig.update_layout(
            font={"family": "Cairo, sans-serif", "size": 14, "color": "#17211e"},
            title_font={"size": 20, "color": "#123f3a"},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(255,253,248,0.92)",
            xaxis={"title": "الوكيل", "tickfont": {"color": "#17211e", "size": 13}},
            yaxis={"title": "عدد المهام", "tickfont": {"color": "#17211e", "size": 13},
                   "rangemode": "tozero", "dtick": 1, "gridcolor": "#d8cfbd"},
            margin={"l": 30, "r": 20, "t": 65, "b": 70},
            showlegend=False,
        )
        st.plotly_chart(agent_fig, width="stretch")
    else:
        st.info("لا توجد مهام مسندة إلى الوكلاء بعد؛ سيظهر الرسم هنا عند تسجيل أول مهمة.")


def _autopilot_box(company: Company) -> None:
    """Chat-style command center for local planning and CRUD."""
    role = CurrentUser.get_role()
    if not has_permission(role, "dashboard.read"):
        return
    st.subheader("مساعدك")
    st.caption("اكتب أمراً محلياً مثل «أنشئ مهمة متابعة العملاء»، «اعرض مهامي»، أو «نفذ لي برنامج مقهى».")
    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []

    for message in st.session_state["chat_messages"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input(
        "أعطني أمراً...",
        submit_mode="disable",
        key="aicos_chat_input",
    )
    if prompt:
        st.session_state["chat_messages"].append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant", avatar=":material/smart_toy:"):
            with st.status(":shimmer[أفهم الأمر وأجهز النتيجة]", type="compact") as status:
                try:
                    outcome = run_chat_command(
                        company,
                        prompt,
                        actor=CurrentUser.get_username(),
                        context={
                            "last_execute_result": st.session_state.get("last_execute_result")
                        },
                    )
                    status.update(label="اكتملت المهمة", state="complete")
                except (ValueError, ValidationError, PermissionDenied, LookupError) as exc:
                    status.update(label="تعذر تنفيذ الأمر", state="error")
                    st.error(str(exc))
                    outcome = None

            if outcome:
                st.markdown(outcome["summary"])
                if outcome["intent"] == "execute_request":
                    result = outcome["result"]
                    st.session_state["last_execute_result"] = outcome
                    invalidate_task_caches()
                    get_dashboard_data.clear()
                    for line in describe_result(result):
                        st.markdown(line)
                    report = build_report(result)
                    st.download_button(
                        "تحميل الخطة الكاملة",
                        report.encode("utf-8"),
                        file_name="plan.md",
                        mime="text/markdown",
                        key=f"chat_report_{len(st.session_state['chat_messages'])}",
                    )
                    for draft in result["deliverables"]:
                        with st.expander(draft["capability_name"]):
                            st.markdown(draft["content"])
                    for warning in result["warnings"]:
                        st.caption(warning)
                elif outcome["intent"].startswith("search_"):
                    rows = outcome["rows"]
                    if rows:
                        st.dataframe(rows, width="stretch", hide_index=True)
                    else:
                        st.info("لا توجد نتائج مطابقة.")
                elif outcome["intent"] == "run_agents":
                    rows = outcome["rows"]
                    if rows:
                        st.dataframe(rows, width="stretch", hide_index=True)
                elif outcome["intent"] in ("help", "continue_request", "complete_task"):
                    if outcome["intent"] == "help":
                        st.pills(
                            "أمثلة للأوامر:",
                            outcome["suggestions"],
                            label_visibility="collapsed",
                            key=f"chat_suggestions_{len(st.session_state['chat_messages'])}",
                        )
                elif outcome["intent"] in ("create_client", "create_project", "create_task"):
                    invalidate_task_caches()
                    get_dashboard_data.clear()
                    st.json(outcome["row"])

        response_text = outcome["summary"] if outcome else "تعذر تنفيذ الأمر."
        st.session_state["chat_messages"].append({
            "role": "assistant",
            "content": response_text,
        })


def page_dashboard(company: Company) -> None:
    st.header("الرئيسية")
    db = company.db
    dashboard_data = get_dashboard_data(db.path)
    clients = dashboard_data["clients"]
    projects = dashboard_data["projects"]
    tasks = dashboard_data["tasks"]
    summary = dashboard_data["summary"]

    _autopilot_box(company)

    columns = st.columns(3)
    columns[0].metric("العملاء", len(clients))
    columns[1].metric("المشاريع", len(projects))
    columns[2].metric("المهام", len(tasks))

    if can_view_dashboard_finances(CurrentUser.get_role()) and summary["money"]:
        st.subheader("الحسابات")
        for row in summary["money"]:
            m1, m2, m3 = st.columns(3)
            m1.metric(f"الدخل ({row['currency']})", f"{row['income']:,.2f}")
            m2.metric(f"المصروفات ({row['currency']})", f"{row['expense']:,.2f}")
            m3.metric(f"الربح ({row['currency']})", f"{row['profit']:,.2f}")

    if tasks:
        st.subheader("حالة المهام")
        df = pd.DataFrame(tasks)
        df["status"] = df["status"].map(lambda v: ar(TASK_AR, v))
        counts = df.groupby("status").size().reset_index(name="العدد")
        fig = px.bar(counts, x="status", y="العدد", labels={"status": "الحالة"})
        fig.update_layout(showlegend=False, margin={"l": 20, "r": 20, "t": 10, "b": 30},
                          yaxis={"rangemode": "tozero", "dtick": 1})
        st.plotly_chart(fig, width="stretch")

    with st.expander("تفاصيل إضافية (آخر التعديلات والوكلاء)"):
        _dashboard_details(db, build_agent_overview(tasks))
    st.caption(f"AICompanyOS v{APP_VERSION}")


def page_agents(company: Company) -> None:
    st.header("مركز الوكلاء")
    agents = company.db.list_agents()
    tasks = company.db.list_tasks()
    for agent in agents:
        mine = [t for t in tasks if t["agent"] == agent["name"]]
        active = sum(1 for t in mine if t["status"] in ("assigned", "in_progress"))
        st.success(f"{ar(AGENT_AR, agent['name'])} — {agent['specialty']} "
                   f"(مهام نشطة: {active}، الإجمالي: {len(mine)})")

    st.subheader("تشغيل الوكلاء")
    st.caption("المصنِّف يصنّف المهام الجديدة ويرفض المحظور منها، والمدير يسندها للمنفِّذ. "
               "المحاسب يسجّل دخلاً للمهام المكتملة مرة واحدة لكل مهمة، فشغّله بعد التأكد من استلام المبلغ.")
    col1, col2 = st.columns(2)
    results = None
    if col1.button("▶️ تشغيل المصنِّف والمدير"):
        results = agents_mod.run_pipeline(company.db)
    if col2.button("تشغيل المحاسب"):
        results = agents_mod.run_accountant(company.db)
    if results is not None:
        if results:
            st.success(f"تم تنفيذ {len(results)} إجراء")
        else:
            st.info("لا يوجد شيء للتنفيذ الآن.")

    st.subheader("سجل النشاط")
    table(company.db.list_activity(),
          {"created_at": "الوقت", "agent": "الوكيل", "action": "الإجراء", "task_id": "رقم المهمة"},
          {"agent": AGENT_AR})



def page_role_agents(company: Company) -> None:
    st.header("مركز الوكلاء السبعة")
    st.caption(
        "اختر دوراً واكتب المهمة للحصول على خطة منظمة. الافتراضي محلي ومجاني؛ "
        "إذا كان مزود مجاني مضبوطاً، يُستخدم فقط لصياغة المسودة ويسبقها الرجوع للقواعد المحلية عند الفشل."
    )
    st.subheader("الوكلاء السبعة")
    agent_cards = list_role_agents(company.settings.db_path)
    card_rows = st.columns(3)
    for index, agent in enumerate(agent_cards):
        with card_rows[index % 3]:
            last_activity = agent["last_activity"] or "لا يوجد نشاط مسجل"
            st.info(
                f"**{agent['name']}**\n\n"
                f"الدور: {agent['role']}\n\n"
                f"الحالة: {agent['status']}\n\n"
                f"عدد المهام: {agent['tasks_count']}\n\n"
                f"آخر نشاط: {last_activity}"
            )
    overview = build_agent_overview(company.db.list_tasks())
    active_count = sum(item["status"] == "active" for item in overview)
    ready_count = sum(item["status"] == "ready" for item in overview)
    m1, m2, m3 = st.columns(3)
    m1.metric("إجمالي الوكلاء", len(overview))
    m2.metric("وكلاء نشطون", active_count)
    m3.metric("وكلاء جاهزون", ready_count)
    st.dataframe(
        [{
            "الوكيل": item["name_ar"],
            "الحالة": {"active": "نشط", "ready": "جاهز", "disabled": "معطل"}[item["status"]],
            "إجمالي المهام": item["task_count"],
            "المهام النشطة": item["active_task_count"],
            "المهام المكتملة": item["completed_task_count"],
        } for item in overview],
        width="stretch", hide_index=True,
    )
    labels = {key: value["name_ar"] for key, value in role_agents.AGENTS.items()}
    selected = st.selectbox("الوكيل", list(labels), format_func=lambda key: labels[key])
    st.info(role_agents.AGENTS[selected]["purpose"])
    brief = st.text_area("وصف المهمة أو المشروع", height=150,
                         placeholder="مثال: نريد إطلاق متجر إلكتروني لبيع المنتجات المحلية...")
    if st.button("تشغيل الوكيل", type="primary", key="run_role_agent"):
        try:
            result = role_agents.run_agent(selected, brief)
            st.session_state["role_agent_result"] = result
            company.db.add_activity(selected, f"تم إعداد خطة أولية: {result['title']}")
        except ValueError as exc:
            st.warning(str(exc))

    result = st.session_state.get("role_agent_result")
    if result:
        st.subheader(result["title"])
        st.caption(f"{result['agent']} · {result['mode']}")
        st.markdown("**المهمة:** " + result["brief"])
        st.markdown("**خطوات العمل المقترحة**")
        for step in result["steps"]:
            st.markdown(f"- {step}")
        st.markdown("**أسئلة يجب حسمها**")
        for question in result["questions"]:
            st.markdown(f"- {question}")
        st.markdown("**ضوابط مشتركة**")
        for item in result["common"]:
            st.markdown(f"- {item}")
        st.warning(result["notice"])


def page_agent_runs(company: Company) -> None:
    st.header("موافقات تشغيل الوكلاء")
    st.caption("يُنشئ الوكيل خطة محلية أولية مرتبطة بمهمة مسندة إليه. لا يحدث أي تنفيذ خارجي تلقائي؛ الاعتماد بشري، وتسجيل النتيجة يتم يدوياً.")
    tasks = [task for task in company.db.list_tasks() if task.get("role_agent_key")]
    if not tasks:
        st.info("لا توجد مهام مسندة إلى وكلاء متخصصين. أسند مهمة من صفحة المهام أولاً.")
    else:
        task_options = {
            f"#{task['id']} — {task['title']} ({task['role_agent_key']})": task
            for task in tasks
        }
        selected_label = st.selectbox("المهمة المسندة", list(task_options), key="agent_run_task")
        selected_task = task_options[selected_label]
        if st.button("إنشاء خطة الوكيل للمهمة", type="primary"):
            try:
                brief = (selected_task.get("title", "") + "\n" +
                         selected_task.get("description", "")).strip()
                plan = role_agents.run_agent(selected_task["role_agent_key"], brief)
                run = company.db.create_role_agent_run(
                    selected_task["id"], selected_task["role_agent_key"], plan,
                    requested_by=CurrentUser.get_username(),
                )
                st.session_state["selected_role_agent_run_id"] = run["id"]
                st.success(f"تم حفظ الخطة في سجل التشغيل #{run['id']} وهي تنتظر الموافقة.")
            except (ValueError, LookupError, ValidationError) as exc:
                st.warning(str(exc))

    runs = company.db.list_role_agent_runs(limit=100)
    st.subheader("سجل التشغيل والمراجعة")
    if not runs:
        st.info("لم يتم إنشاء خطط تشغيل بعد.")
        return
    status_ar = {
        "awaiting_approval": "بانتظار الموافقة",
        "approved": "معتمدة — بانتظار تسجيل النتيجة",
        "completed": "مكتملة",
        "rejected": "مرفوضة",
    }
    for run in runs:
        with st.expander(
            f"#{run['id']} · المهمة #{run['task_id']} · {run['role_agent_key']} · {status_ar[run['status']]}",
            expanded=(run["id"] == st.session_state.get("selected_role_agent_run_id")),
        ):
            plan = run["plan"]
            st.markdown(f"**{plan.get('title', 'خطة الوكيل')}**")
            st.write(plan.get("brief", ""))
            for step in plan.get("steps", []):
                st.markdown(f"- {step}")
            st.caption(f"أنشأها: {run['requested_by']} · {run['created_at']} · {plan.get('mode', '')}")
            if run["status"] == "awaiting_approval":
                st.warning("راجع الخطة قبل اعتمادها. الاعتماد لا يشغّل إجراءات خارجية.")
                c1, c2 = st.columns(2)
                if c1.button("اعتماد الخطة", key=f"approve_run_{run['id']}"):
                    try:
                        company.db.review_role_agent_run(
                            run["id"], "approved", CurrentUser.get_username()
                        )
                        st.rerun()
                    except (ValueError, LookupError, ValidationError) as exc:
                        fail(exc)
                if c2.button("رفض الخطة", key=f"reject_run_{run['id']}"):
                    try:
                        company.db.review_role_agent_run(
                            run["id"], "rejected", CurrentUser.get_username()
                        )
                        st.rerun()
                    except (ValueError, LookupError, ValidationError) as exc:
                        fail(exc)
            elif run["status"] == "approved":
                outcome = st.text_area("النتيجة الفعلية بعد مراجعة العمل", key=f"run_result_{run['id']}")
                if st.button("حفظ النتيجة", key=f"complete_run_{run['id']}"):
                    try:
                        company.db.complete_role_agent_run(
                            run["id"], outcome, CurrentUser.get_username()
                        )
                        st.rerun()
                    except (ValueError, LookupError, ValidationError) as exc:
                        fail(exc)
            elif run["status"] == "completed":
                st.markdown("**النتيجة المسجلة:**")
                st.write(run.get("result", ""))


def page_clients(company: Company) -> None:
    st.header("العملاء")
    table(company.db.list_clients(),
          {"id": "الرقم", "name": "الاسم", "email": "البريد", "phone": "الهاتف", "created_at": "تاريخ الإضافة"})

    with st.form("add_client", clear_on_submit=True):
        st.subheader("إضافة عميل")
        name = st.text_input("الاسم")
        email = st.text_input("البريد الإلكتروني (اختياري)")
        phone = st.text_input("الهاتف (اختياري)")
        if st.form_submit_button("حفظ"):
            try:
                company.add_client({"name": name, "email": email, "phone": phone},
                                   user_name=CurrentUser.get_username())
                st.success("تمت إضافة العميل")
                st.rerun()
            except ValidationError as exc:
                fail(exc)

    clients = company.db.list_clients()
    if clients:
        with st.expander("تعديل عميل"):
            options = {f"{c['id']} — {c['name']}": c for c in clients}
            choice = st.selectbox("اختر العميل", list(options), key="edit_client")
            current = options[choice]
            cid = current["id"]
            new_name = st.text_input("الاسم", value=current["name"], key=f"ec_name_{cid}")
            new_email = st.text_input("البريد الإلكتروني (اختياري)", value=current["email"], key=f"ec_email_{cid}")
            new_phone = st.text_input("الهاتف (اختياري)", value=current["phone"], key=f"ec_phone_{cid}")
            if st.button("حفظ التعديل", key="edit_client_btn"):
                try:
                    company.update_client(cid, {"name": new_name, "email": new_email, "phone": new_phone},
                                          user_name=CurrentUser.get_username())
                    st.success("تم تعديل العميل")
                    st.rerun()
                except (ValidationError, LookupError) as exc:
                    fail(exc)

        with st.expander("حذف عميل"):
            options = {f"{c['id']} — {c['name']}": c["id"] for c in clients}
            choice = st.selectbox("اختر العميل", list(options), key="del_client")
            sure = st.checkbox("أؤكد الحذف", key="del_client_ok")
            if st.button("حذف", key="del_client_btn") and sure:
                company.delete_client(options[choice], user_name=CurrentUser.get_username())
                st.rerun()


def page_projects(company: Company) -> None:
    st.header("المشاريع")
    table(company.db.list_projects(),
          {"id": "الرقم", "name": "المشروع", "client_name": "العميل", "status": "الحالة",
           "budget": "الميزانية", "currency": "العملة"},
          {"status": PROJECT_AR})

    clients = company.db.list_clients()
    client_options = {"— بدون عميل —": None, **{f"{c['id']} — {c['name']}": c["id"] for c in clients}}
    with st.form("add_project", clear_on_submit=True):
        st.subheader("إضافة مشروع")
        name = st.text_input("اسم المشروع")
        client = st.selectbox("العميل", list(client_options))
        status = st.selectbox("الحالة", PROJECT_STATUSES, format_func=lambda v: ar(PROJECT_AR, v))
        budget = st.number_input("الميزانية", min_value=0.0, step=10.0)
        currency = st.selectbox("العملة", CURRENCIES, index=CURRENCIES.index(company.settings.default_currency)
                                if company.settings.default_currency in CURRENCIES else 0)
        if st.form_submit_button("حفظ"):
            try:
                company.add_project({"name": name, "client_id": client_options[client],
                                     "status": status, "budget": budget, "currency": currency},
                                    user_name=CurrentUser.get_username())
                st.success("تمت إضافة المشروع")
                st.rerun()
            except (ValidationError, LookupError) as exc:
                fail(exc)

    projects = company.db.list_projects()
    if projects:
        with st.expander("تعديل مشروع"):
            options = {f"{p['id']} — {p['name']}": p for p in projects}
            choice = st.selectbox("اختر المشروع", list(options), key="full_edit_project")
            current = options[choice]
            pid = current["id"]
            new_name = st.text_input("اسم المشروع", value=current["name"], key=f"ep_name_{pid}")
            client_keys = list(client_options)
            current_client = next((k for k, v in client_options.items() if v == current["client_id"]),
                                  client_keys[0])
            new_client = st.selectbox("العميل", client_keys, index=client_keys.index(current_client),
                                      key=f"ep_client_{pid}")
            new_status = st.selectbox("الحالة", PROJECT_STATUSES, index=PROJECT_STATUSES.index(current["status"]),
                                      format_func=lambda v: ar(PROJECT_AR, v), key=f"ep_status_{pid}")
            new_budget = st.number_input("الميزانية", min_value=0.0, step=10.0,
                                         value=float(current["budget"]), key=f"ep_budget_{pid}")
            if st.button("حفظ تعديل المشروع", key="full_edit_project_btn"):
                try:
                    company.update_project(pid, {
                        "name": new_name, "client_id": client_options[new_client], "status": new_status,
                        "budget": new_budget, "currency": current["currency"],
                    }, user_name=CurrentUser.get_username())
                    st.success("تم تعديل المشروع")
                    st.rerun()
                except (ValidationError, LookupError) as exc:
                    fail(exc)

        with st.expander("تغيير حالة أو حذف مشروع"):
            options = {f"{p['id']} — {p['name']}": p["id"] for p in projects}
            choice = st.selectbox("اختر المشروع", list(options), key="edit_project")
            new_status = st.selectbox("الحالة الجديدة", PROJECT_STATUSES,
                                      format_func=lambda v: ar(PROJECT_AR, v), key="edit_project_status")
            col1, col2 = st.columns(2)
            if col1.button("تحديث الحالة"):
                company.set_project_status(options[choice], new_status,
                                           user_name=CurrentUser.get_username())
                st.rerun()
            sure = col2.checkbox("أؤكد الحذف", key="del_project_ok")
            if col2.button("حذف المشروع") and sure:
                company.delete_project(options[choice], user_name=CurrentUser.get_username())
                st.rerun()


@st.dialog("تأكيد نقل المهمة إلى المحذوفات")
def confirm_delete_dialog(company: Company, task_id: int, user_name: str) -> None:
    st.warning("سيتم نقل المهمة إلى المحذوفات. ستبقى بياناتها وروابطها المالية وموافقات الوكلاء محفوظة، ويمكن استعادتها لاحقاً.")
    col_confirm, col_cancel = st.columns(2)
    with col_confirm:
        if st.button("نعم، احذف المهمة", type="primary", key="confirm_task_delete"):
            try:
                company.soft_delete_task(task_id, user_name=user_name)
                invalidate_task_caches()
                notify_and_refresh("تم نقل المهمة إلى المحذوفات وتسجيل العملية.")
            except (LookupError, ValueError) as exc:
                fail(exc)
    with col_cancel:
        if st.button("إلغاء", key="cancel_task_delete"):
            st.rerun()


def page_tasks(company: Company) -> None:
    st.header("إدارة المهام")
    user_name = st.text_input(
        "المستخدم الحالي",
        value=CurrentUser.get_username(),
        max_chars=100,
        key="audit_user_input",
        disabled=True,
        help="هوية المستخدم الذي سجل الدخول، وتُستخدم في سجل التدقيق.",
    ).strip() or "system"
    CurrentUser.set_username(user_name)
    user_name = CurrentUser.get_username()

    tasks = get_tasks(company.settings.db_path)
    clients = company.db.list_clients()
    projects = company.db.list_projects()
    client_options = {"— بدون عميل —": None, **{
        f"#{item['id']} — {item['name']}": item["id"] for item in clients
    }}
    project_options = {"— بدون مشروع —": None, **{
        f"#{item['id']} — {item['name']}": item["id"] for item in projects
    }}
    agents = company.db.list_agents()
    role_agents = company.db.list_role_agents()
    pipeline_names = [item["name"] for item in agents]
    role_labels = {"— بدون إسناد —": None, **{
        f"{item['name']} — {item['role']}": item["agent_key"] for item in role_agents
    }}

    st.subheader("جميع المهام")
    search_query = st.text_input(
        "بحث سريع في المهام (العنوان، الوصف، أو العميل)",
        key="global_task_search",
    )
    status_filter = st.selectbox(
        "تصفية حسب الحالة", ["الكل", *TASK_STATUSES],
        format_func=lambda value: value if value == "الكل" else ar(TASK_AR, value),
        key="tasks_status_filter",
    )
    clients_for_search = clients if search_query.strip() else []
    projects_for_search = projects if search_query.strip() else []
    searched_tasks = search_tasks(tasks, search_query, clients_for_search, projects_for_search)
    visible_tasks = [
        item for item in searched_tasks
        if status_filter == "الكل" or item["status"] == status_filter
    ]
    role_agent_names = {item["agent_key"]: item["role"] for item in role_agents}
    client_names = {item["id"]: item["name"] for item in clients}
    project_names = {item["id"]: item["name"] for item in projects}
    task_rows = []
    for item in visible_tasks:
        row = dict(item)
        analysis = SmartTaskAnalyzer.analyze_and_classify(
            f"{item['title']} {item.get('description', '')}"
        )
        row["suggested_role_agent"] = role_agent_names.get(
            analysis["suggested_role_agent"], analysis["suggested_role_agent"]
        )
        row["role_agent_key"] = role_agent_names.get(
            item.get("role_agent_key"), item.get("role_agent_key") or "—"
        )
        row["client_name"] = client_names.get(item.get("client_id"), "—")
        row["project_name"] = project_names.get(item.get("project_id"), "—")
        task_rows.append(row)
    st.caption("اقتراح الوكيل المتخصص ناتج عن تحليل محلي للكلمات المفتاحية؛ لا يتم الإسناد تلقائياً. أكد الإسناد من تبويب تعديل / إسناد.")
    table(task_rows, {
        "id": "الرقم", "title": "المهمة", "description": "الوصف",
        "priority": "الأولوية", "status": "الحالة", "agent": "وكيل Pipeline",
        "suggested_role_agent": "اقتراح الوكيل المتخصص",
        "role_agent_key": "الوكيل المتخصص المعيّن",
        "client_name": "العميل", "project_name": "المشروع",
        "created_at": "تاريخ الإنشاء",
    }, {"status": TASK_AR, "agent": AGENT_AR})

    tab_create, tab_update, tab_delete, tab_restore = st.tabs(["إضافة مهمة", "تعديل / إسناد", "نقل إلى المحذوفات", "استعادة مهمة"])
    with tab_create:
        st.subheader("التحليل الذكي قبل إنشاء المهمة")
        with st.form("task_analysis_form"):
            analysis_input = st.text_area(
                "اكتب وصف المهمة لتحليلها",
                key="task_analysis_input",
                max_chars=5000,
                placeholder="مثال: ترجمة 500 كلمة بشكل عاجل للعميل...",
            )
            analyze_submitted = st.form_submit_button("تحليل المهمة")
        if analyze_submitted:
            if not analysis_input.strip():
                st.warning("أدخل وصف المهمة أولاً.")
            else:
                st.session_state["task_creation_analysis"] = SmartTaskAnalyzer.analyze_and_classify(
                    analysis_input
                )
                st.session_state["task_creation_analysis_text"] = analysis_input
        analysis = st.session_state.get("task_creation_analysis")
        analyzed_text = st.session_state.get("task_creation_analysis_text", "")
        if analysis:
            role_name = role_agents.AGENTS.get(
                analysis["suggested_role_agent"], {}
            ).get("name_ar", analysis["suggested_role_agent"])
            st.success(
                f"الفئة: {analysis['category']} · الأولوية المقترحة: {analysis['priority']} "
                f"· وكيل Pipeline: {analysis['suggested_agent']} · الوكيل المتخصص: {role_name}"
            )
            st.caption("هذا اقتراح محلي بالكلمات المفتاحية، وليس تنفيذاً أو إسناداً تلقائياً.")

        with st.form("task_create_form", clear_on_submit=True):
            title = st.text_input("عنوان المهمة", max_chars=200)
            description = st.text_area(
                "الوصف", value=analyzed_text, max_chars=5000, key="task_create_description"
            )
            source = st.text_input("المصدر")
            category = st.text_input(
                "التصنيف", value=analysis["category"] if analysis else ""
            )
            price = st.number_input("القيمة", min_value=0.0, step=1.0)
            priorities = ["low", "normal", "high", "urgent"]
            suggested_priority = analysis["priority"] if analysis else "normal"
            priority = st.selectbox(
                "الأولوية", priorities,
                index=priorities.index(suggested_priority),
            )
            suggested_pipeline = analysis["suggested_agent"] if analysis else ""
            pipeline_options = ["— بدون إسناد —", *pipeline_names]
            pipeline_index = pipeline_options.index(suggested_pipeline) if suggested_pipeline in pipeline_options else 0
            pipeline_agent = st.selectbox(
                "وكيل Pipeline", pipeline_options, index=pipeline_index
            )
            role_options = list(role_labels)
            role_agent = st.selectbox(
                "الوكيل المتخصص (اختياري — يتطلب تأكيدك)", role_options
            )
            selected_client = st.selectbox(
                "العميل المرتبط (اختياري)", list(client_options), key="task_create_client"
            )
            selected_project = st.selectbox(
                "المشروع المرتبط (اختياري)", list(project_options), key="task_create_project"
            )
            if st.form_submit_button("إنشاء المهمة"):
                try:
                    created = company.add_task({
                        "title": title, "description": description, "source": source,
                        "category": category, "price": price,
                        "currency": company.settings.default_currency,
                        "priority": priority,
                        "client_id": client_options[selected_client],
                        "project_id": project_options[selected_project],
                    }, user_name=user_name)
                    if pipeline_agent != "— بدون إسناد —":
                        company.update_task(created["id"], {
                            "agent": pipeline_agent, "user_name": user_name,
                        })
                    selected_role_key = role_labels[role_agent]
                    if selected_role_key:
                        company.assign_role_agent(
                            created["id"], selected_role_key, user_name=user_name
                        )
                    invalidate_task_caches()
                    st.session_state.pop("task_creation_analysis", None)
                    st.session_state.pop("task_creation_analysis_text", None)
                    st.session_state.pop("task_analysis_input", None)
                    notify_and_refresh(f"تم إنشاء المهمة رقم {created['id']}")
                except (ValidationError, LookupError, ValueError) as exc:
                    fail(exc)

    with tab_update:
        if not tasks:
            st.info("لا توجد مهام لتعديلها.")
        else:
            task_options = {f"#{item['id']} — {item['title']}": item["id"] for item in tasks}
            selected_label = st.selectbox("اختر المهمة", list(task_options), key="task_edit_choice")
            selected = next(item for item in tasks if item["id"] == task_options[selected_label])
            with st.form("task_update_form"):
                edit_title = st.text_input("العنوان", value=selected["title"], max_chars=200)
                edit_description = st.text_area("الوصف", value=selected["description"], max_chars=5000)
                edit_source = st.text_input("المصدر", value=selected["source"])
                edit_category = st.text_input("التصنيف", value=selected["category"])
                edit_price = st.number_input("القيمة", min_value=0.0, value=float(selected["price"]), step=1.0)
                priorities = ["low", "normal", "high", "urgent"]
                edit_priority = st.selectbox("الأولوية", priorities,
                    index=priorities.index(selected.get("priority", "normal")))
                edit_status = st.selectbox("الحالة", TASK_STATUSES,
                    index=TASK_STATUSES.index(selected["status"]),
                    format_func=lambda value: ar(TASK_AR, value))
                current_pipeline = selected.get("agent") or "— بدون إسناد —"
                pipeline_index = (["— بدون إسناد —", *pipeline_names].index(current_pipeline)
                                  if current_pipeline in ["— بدون إسناد —", *pipeline_names] else 0)
                edit_pipeline = st.selectbox("وكيل Pipeline", ["— بدون إسناد —", *pipeline_names],
                                             index=pipeline_index)
                current_role = next((label for label, key in role_labels.items()
                                     if key == selected.get("role_agent_key")), "— بدون إسناد —")
                edit_role = st.selectbox("وكيل الدور", list(role_labels),
                                         index=list(role_labels).index(current_role))
                current_client = next(
                    (label for label, value in client_options.items()
                     if value == selected.get("client_id")),
                    "— بدون عميل —",
                )
                current_project = next(
                    (label for label, value in project_options.items()
                     if value == selected.get("project_id")),
                    "— بدون مشروع —",
                )
                edit_client = st.selectbox(
                    "العميل المرتبط", list(client_options),
                    index=list(client_options).index(current_client),
                    key="task_edit_client",
                )
                edit_project = st.selectbox(
                    "المشروع المرتبط", list(project_options),
                    index=list(project_options).index(current_project),
                    key="task_edit_project",
                )
                if st.form_submit_button("حفظ التعديلات"):
                    try:
                        company.update_task(selected["id"], {
                            "title": edit_title, "description": edit_description,
                            "source": edit_source, "category": edit_category,
                            "price": edit_price, "currency": company.settings.default_currency,
                            "priority": edit_priority, "status": edit_status,
                            "agent": "" if edit_pipeline == "— بدون إسناد —" else edit_pipeline,
                            "client_id": client_options[edit_client],
                            "project_id": project_options[edit_project],
                            "user_name": user_name,
                        })
                        role_key = role_labels[edit_role]
                        if role_key and role_key != selected.get("role_agent_key"):
                            company.assign_role_agent(selected["id"], role_key, user_name=user_name)
                        elif not role_key and selected.get("role_agent_key"):
                            company.unassign_role_agent(selected["id"], user_name=user_name)
                        invalidate_task_caches()
                        notify_and_refresh("تم تحديث المهمة.")
                    except (ValidationError, LookupError, ValueError) as exc:
                        fail(exc)

            st.markdown("---")
            st.subheader("الفواتير والتقارير")
            st.caption("يمكنك طباعة هذه الفاتورة أو حفظها كملف PDF مباشرة من المتصفح.")

            if st.button(
                "عرض فاتورة المهمة الحالية",
                type="secondary",
                key="show_selected_task_invoice",
            ):
                client_name = "عميل نقدي"
                client_id = selected.get("client_id")
                if client_id:
                    clients = company.db.list_clients()
                    client_match = next(
                        (client for client in clients if client["id"] == client_id),
                        None,
                    )
                    if client_match:
                        client_name = client_match["name"]

                project_name = next(
                    (project["name"] for project in projects
                     if project["id"] == selected.get("project_id")),
                    "",
                )
                display_task = {
                    **selected, "client_name": client_name, "project_name": project_name
                }
                invoice_html = generate_invoice_html(
                    task=display_task,
                    company_name=(
                        getattr(company.settings, "company_name", None) or "AICompanyOS"
                    ),
                    currency=(
                        selected.get("currency")
                        or getattr(company.settings, "default_currency", "ر.س")
                    ),
                )
                components.html(invoice_html, height=700, scrolling=True)

    with tab_delete:
        if not tasks:
            st.info("لا توجد مهام لحذفها.")
        else:
            delete_options = {f"#{item['id']} — {item['title']}": item["id"] for item in tasks}
            delete_label = st.selectbox("المهمة المراد حذفها", list(delete_options), key="task_delete_choice")
            if st.button("نقل المهمة إلى المحذوفات", type="primary", key="open_task_delete_dialog"):
                confirm_delete_dialog(company, delete_options[delete_label], user_name)

    with tab_restore:
        deleted_tasks = company.db.list_deleted_tasks()
        if not deleted_tasks:
            st.info("لا توجد مهام في المحذوفات.")
        else:
            deleted_options = {
                f"#{item['id']} — {item['title']} · {item.get('deleted_at', '')}": item["id"]
                for item in deleted_tasks
            }
            restore_label = st.selectbox(
                "اختر المهمة المراد استعادتها", list(deleted_options), key="task_restore_choice"
            )
            selected_deleted = next(
                item for item in deleted_tasks if item["id"] == deleted_options[restore_label]
            )
            st.caption(
                f"حُذفت بواسطة: {selected_deleted.get('deleted_by') or 'غير محدد'} · "
                "الاستعادة تحتفظ بالعميل والمشروع والبيانات المالية المرتبطة."
            )
            if st.button("استعادة المهمة", type="primary", key="restore_task_button"):
                try:
                    company.restore_task(selected_deleted["id"], user_name=user_name)
                    invalidate_task_caches()
                    notify_and_refresh("تمت استعادة المهمة بنجاح.")
                except (LookupError, ValueError, ValidationError) as exc:
                    fail(exc)

    st.caption("كل عمليات الإنشاء والتعديل والنقل إلى المحذوفات والاستعادة تسجل المستخدم والكيان في سجل التدقيق.")

def page_finance(company: Company) -> None:
    st.header("الحسابات")
    for row in company.db.summary()["money"]:
        a, b, c = st.columns(3)
        a.metric(f"الدخل ({row['currency']})", f"{row['income']:,.2f}")
        b.metric(f"المصروفات ({row['currency']})", f"{row['expense']:,.2f}")
        c.metric(f"الربح ({row['currency']})", f"{row['profit']:,.2f}")

    table(company.db.list_ledger(),
          {"id": "الرقم", "kind": "النوع", "amount": "المبلغ", "currency": "العملة",
           "task_id": "رقم المهمة", "note": "ملاحظة", "created_at": "التاريخ"},
          {"kind": KIND_AR})

    tasks = company.db.list_tasks()
    task_options = {"— بدون مهمة —": None, **{f"{t['id']} — {t['title']}": t["id"] for t in tasks}}
    with st.form("add_ledger", clear_on_submit=True):
        st.subheader("تسجيل عملية")
        kind = st.selectbox("النوع", list(KIND_AR), format_func=lambda v: KIND_AR[v])
        amount = st.number_input("المبلغ", min_value=0.0, step=1.0)
        currency = st.selectbox("العملة", CURRENCIES, index=CURRENCIES.index(company.settings.default_currency)
                                if company.settings.default_currency in CURRENCIES else 0)
        task = st.selectbox("المهمة المرتبطة", list(task_options))
        note = st.text_input("ملاحظة (اختياري)")
        if st.form_submit_button("حفظ"):
            try:
                company.add_ledger({"kind": kind, "amount": amount, "currency": currency,
                                    "task_id": task_options[task], "note": note},
                                   user_name=CurrentUser.get_username())
                st.success("تم تسجيل العملية")
                st.rerun()
            except (ValidationError, LookupError) as exc:
                fail(exc)

    ledger_entries = company.db.list_ledger()
    if ledger_entries:
        st.subheader("تعديل أو حذف قيد مالي")
        ledger_labels = {
            f"#{item['id']} — {KIND_AR[item['kind']]} {item['amount']:,.2f} {item['currency']}": item
            for item in ledger_entries
        }
        selected_label = st.selectbox("اختر القيد المالي", list(ledger_labels), key="ledger_edit_choice")
        selected_entry = ledger_labels[selected_label]
        with st.form("edit_ledger_form"):
            edit_kind = st.selectbox(
                "النوع", list(KIND_AR),
                index=list(KIND_AR).index(selected_entry["kind"]),
                format_func=lambda value: KIND_AR[value],
            )
            edit_amount = st.number_input(
                "المبلغ", min_value=0.01, step=1.0, value=float(selected_entry["amount"])
            )
            edit_currency = st.selectbox(
                "العملة", CURRENCIES,
                index=CURRENCIES.index(selected_entry["currency"])
                if selected_entry["currency"] in CURRENCIES else 0,
            )
            current_task = next(
                (label for label, value in task_options.items()
                 if value == selected_entry["task_id"]),
                "— بدون مهمة —",
            )
            edit_task = st.selectbox(
                "المهمة المرتبطة", list(task_options),
                index=list(task_options).index(current_task),
            )
            edit_note = st.text_input("ملاحظة", value=selected_entry["note"], max_chars=500)
            if st.form_submit_button("حفظ تعديل القيد"):
                try:
                    company.update_ledger(
                        selected_entry["id"],
                        {"kind": edit_kind, "amount": edit_amount, "currency": edit_currency,
                         "task_id": task_options[edit_task], "note": edit_note},
                        user_name=CurrentUser.get_username(),
                    )
                    st.success("تم تعديل القيد وتسجيل التغيير في سجل التدقيق.")
                    st.rerun()
                except (ValidationError, LookupError) as exc:
                    fail(exc)

        with st.expander("حذف قيد مالي"):
            st.warning("سيُحذف القيد من الدفتر، مع الاحتفاظ بلقطة بياناته في سجل التدقيق.")
            confirm_delete = st.checkbox("أؤكد حذف هذا القيد", key="confirm_ledger_delete")
            if st.button("حذف القيد المحدد", key="delete_ledger_entry") and confirm_delete:
                try:
                    company.delete_ledger(
                        selected_entry["id"], user_name=CurrentUser.get_username()
                    )
                    st.success("تم حذف القيد وتسجيل العملية.")
                    st.rerun()
                except LookupError as exc:
                    fail(exc)


    st.divider()
    st.subheader("الفواتير والمدفوعات")
    with st.expander("إنشاء فاتورة من مهمة", expanded=False):
        billable_tasks = [task for task in tasks if float(task.get("price") or 0) > 0]
        if not billable_tasks:
            st.info("لا توجد مهام ذات مبلغ أكبر من صفر لإنشاء فاتورة.")
        else:
            billable_options = {
                f"#{task['id']} — {task['title']} · {task['price']:,.2f} {task['currency']}": task
                for task in billable_tasks
            }
            with st.form("create_invoice_form"):
                selected_task_label = st.selectbox("المهمة", list(billable_options))
                due_date = st.date_input("تاريخ الاستحقاق (اختياري)", value=None)
                invoice_tax_rate = st.number_input(
                    "نسبة الضريبة % (تُضاف فوق سعر المهمة)",
                    min_value=0.0, max_value=100.0, step=0.5, format="%.2f",
                    value=float(company.settings.default_tax_rate),
                )
                invoice_notes = st.text_area("ملاحظات الفاتورة", max_chars=1000)
                if st.form_submit_button("إنشاء مسودة فاتورة"):
                    try:
                        created = company.create_invoice(
                            billable_options[selected_task_label]["id"],
                            due_date=due_date.isoformat() if due_date else None,
                            notes=invoice_notes,
                            user_name=CurrentUser.get_username(),
                            tax_rate=round(invoice_tax_rate, 2),
                        )
                        st.success(
                            f"تم إنشاء مسودة فاتورة بإجمالي {created['amount']:,.2f} "
                            f"{created['currency']}. يُمنح الرقم القانوني عند الإصدار."
                        )
                        st.rerun()
                    except (ValidationError, LookupError, ValueError) as exc:
                        fail(exc)

    company.mark_overdue_invoices(user_name=CurrentUser.get_username())
    invoices = company.db.list_invoices()
    if invoices:
        invoice_rows = []
        for invoice in invoices:
            net_paid = float(invoice["net_paid_amount"])
            balance = round(float(invoice["amount"]) - net_paid, 2)
            invoice_rows.append({
                "رقم الفاتورة": invoice["invoice_number"],
                "المهمة": invoice["task_title"],
                "العميل": invoice["client_name"],
                "قبل الضريبة": f"{(invoice['subtotal'] if invoice['subtotal'] is not None else invoice['amount']):,.2f} {invoice['currency']}",
                "الضريبة": f"{invoice['tax_amount']:,.2f} ({invoice['tax_rate']:g}%)",
                "الإجمالي": f"{invoice['amount']:,.2f} {invoice['currency']}",
                "المحصّل": f"{invoice['paid_amount']:,.2f} {invoice['currency']}",
                "المسترجع": f"{invoice['refunded_amount']:,.2f} {invoice['currency']}",
                "الصافي": f"{net_paid:,.2f} {invoice['currency']}",
                "المتبقي": f"{balance:,.2f} {invoice['currency']}",
                "الحالة": invoice["status"],
                "الاستحقاق": invoice["due_date"] or "—",
            })
        st.dataframe(invoice_rows, width="stretch", hide_index=True)
        with st.expander("ملخص الضريبة المفوترة", expanded=False):
            st.caption(
                "الضريبة على الفواتير الصادرة في الفترة (دون المسودات والملغاة). "
                "هذا تقرير فوترة وليس إقراراً ضريبياً، ولا يخصم المرتجعات."
            )
            today = datetime.now(timezone.utc).date()
            period = st.date_input(
                "الفترة", value=(today.replace(day=1), today), key="tax_summary_period"
            )
            if isinstance(period, tuple) and len(period) == 2:
                try:
                    report = company.tax_summary(period[0].isoformat(), period[1].isoformat())
                    if report["lines"]:
                        st.dataframe(
                            [{
                                "العملة": line["currency"], "النسبة %": line["tax_rate"],
                                "عدد الفواتير": line["invoices"], "الصافي": line["net"],
                                "الضريبة": line["tax"], "الإجمالي": line["gross"],
                            } for line in report["lines"]],
                            width="stretch", hide_index=True,
                        )
                    else:
                        st.info("لا توجد فواتير صادرة في هذه الفترة.")
                except ValueError as exc:
                    fail(exc)
            else:
                st.info("اختر تاريخ البداية والنهاية.")
        invoice_options = {
            f"{item['invoice_number']} — {item['task_title']} ({item['status']})": item
            for item in invoices
        }
        selected_invoice_label = st.selectbox(
            "الفاتورة", list(invoice_options), key="invoice_action_select"
        )
        selected_invoice = invoice_options[selected_invoice_label]
        paid_amount = float(selected_invoice["net_paid_amount"])
        remaining = round(float(selected_invoice["amount"]) - paid_amount, 2)
        if selected_invoice["status"] != "draft":
            st.download_button(
                "تنزيل الفاتورة للطباعة (HTML)",
                data=generate_saved_invoice_html(
                    selected_invoice, load_ui_settings(company.settings.db_path)["company_name"]
                ),
                file_name=f"{selected_invoice['invoice_number']}.html",
                mime="text/html",
                key=f"download_invoice_{selected_invoice['id']}",
            )
        if selected_invoice["status"] == "draft":
            st.warning("هذه فاتورة مسودة؛ يجب إصدارها قبل تسجيل أي دفعة.")
            if st.button("إصدار الفاتورة", key=f"issue_invoice_{selected_invoice['id']}"):
                try:
                    company.issue_invoice(
                        selected_invoice["id"], user_name=CurrentUser.get_username()
                    )
                    st.success("تم إصدار الفاتورة وتسجيل انتقال الحالة في سجل التدقيق.")
                    st.rerun()
                except (ValueError, LookupError) as exc:
                    fail(exc)
        elif selected_invoice["status"] in {"issued", "partially_paid", "overdue"} and remaining > 0:
            st.caption(f"الرصيد المتبقي: {remaining:,.2f} {selected_invoice['currency']}")
            with st.form(f"record_payment_{selected_invoice['id']}"):
                payment_amount = st.number_input(
                    "مبلغ الدفعة", min_value=0.01, max_value=remaining,
                    value=min(remaining, max(0.01, remaining)), step=1.0,
                )
                payment_date = st.date_input("تاريخ الدفع")
                payment_method = st.selectbox(
                    "طريقة الدفع",
                    ["cash", "bank_transfer", "card", "online", "other"],
                    format_func=lambda value: {
                        "cash": "نقداً", "bank_transfer": "تحويل بنكي",
                        "card": "بطاقة", "online": "دفع إلكتروني", "other": "أخرى",
                    }[value],
                )
                payment_reference = st.text_input("مرجع الدفع (اختياري)", max_chars=100)
                payment_note = st.text_input("ملاحظة الدفعة", max_chars=500)
                if st.form_submit_button("تسجيل الدفعة"):
                    try:
                        company.record_payment(
                            selected_invoice["id"],
                            {
                                "amount": payment_amount,
                                "currency": selected_invoice["currency"],
                                "payment_date": payment_date.isoformat(),
                                "method": payment_method,
                                "reference": payment_reference,
                                "note": payment_note,
                            },
                            user_name=CurrentUser.get_username(),
                        )
                        st.success("تم تسجيل الدفعة وربطها تلقائياً بقيد دخل.")
                        st.rerun()
                    except (ValidationError, LookupError, ValueError) as exc:
                        fail(exc)
        elif selected_invoice["status"] == "paid":
            st.success("تم سداد الفاتورة بالكامل.")
        elif selected_invoice["status"] == "void":
            st.info("الفاتورة ملغاة ولا تقبل دفعات.")
        if selected_invoice["status"] in {"draft", "issued", "overdue"} and float(selected_invoice["paid_amount"]) == 0:
            with st.expander("إلغاء الفاتورة"):
                st.warning("سيتم تغيير حالة الفاتورة إلى ملغاة. لا يمكن إلغاء فاتورة عليها دفعات مسجلة.")
                void_reason = st.text_input("سبب الإلغاء", key=f"void_reason_{selected_invoice['id']}", max_chars=500)
                if st.button("تأكيد إلغاء الفاتورة", key=f"void_invoice_{selected_invoice['id']}"):
                    try:
                        company.void_invoice(
                            selected_invoice["id"], void_reason,
                            user_name=CurrentUser.get_username(),
                        )
                        st.success("تم إلغاء الفاتورة وتسجيل العملية في سجل التدقيق.")
                        st.rerun()
                    except (ValidationError, LookupError, ValueError) as exc:
                        fail(exc)

        payments = company.db.list_payments(selected_invoice["id"])
        if payments:
            st.caption("سجل دفعات الفاتورة")
            st.dataframe(
                [{
                    "التاريخ": item["payment_date"],
                    "المبلغ": f"{item['amount']:,.2f} {item['currency']}",
                    "الطريقة": item["method"],
                    "المرجع": item["reference"] or "—",
                    "ملاحظة": item["note"],
                } for item in payments],
                width="stretch", hide_index=True,
            )

            payment_refunds = company.db.list_refunds()
            refund_totals = {}
            for refund in payment_refunds:
                refund_totals[refund["payment_id"]] = (
                    refund_totals.get(refund["payment_id"], 0.0) + float(refund["amount"])
                )
            refundable_payments = [
                item for item in payments
                if float(item["amount"]) - refund_totals.get(item["id"], 0.0) > 0.000001
            ]
            if refundable_payments:
                st.subheader("إرجاع دفعة")
                refund_options = {
                    f"#{item['id']} — {item['amount']:,.2f} {item['currency']} ({item['payment_date']})":
                    item for item in refundable_payments
                }
                selected_payment_label = st.selectbox(
                    "الدفعة المراد إرجاعها", list(refund_options),
                    key=f"refund_payment_select_{selected_invoice['id']}",
                )
                selected_payment = refund_options[selected_payment_label]
                refundable_balance = round(
                    float(selected_payment["amount"]) - refund_totals.get(selected_payment["id"], 0.0), 2
                )
                with st.form(f"refund_payment_form_{selected_payment['id']}"):
                    refund_amount = st.number_input(
                        "مبلغ الإرجاع", min_value=0.01, max_value=refundable_balance,
                        value=refundable_balance, step=1.0,
                    )
                    refund_date = st.date_input("تاريخ الإرجاع")
                    refund_reference = st.text_input("مرجع الإرجاع (اختياري)", max_chars=100)
                    refund_note = st.text_input("سبب / ملاحظة الإرجاع", max_chars=500)
                    if st.form_submit_button("تسجيل الإرجاع"):
                        try:
                            company.refund_payment(
                                selected_payment["id"],
                                {
                                    "amount": refund_amount,
                                    "refund_date": refund_date.isoformat(),
                                    "reference": refund_reference,
                                    "note": refund_note,
                                },
                                user_name=CurrentUser.get_username(),
                            )
                            st.success("تم تسجيل الإرجاع كعملية مصروف وربطه بالدفعة الأصلية.")
                            st.rerun()
                        except (ValidationError, LookupError, ValueError) as exc:
                            fail(exc)
            refunds = company.db.list_refunds()
            invoice_refunds = [item for item in refunds if item["invoice_id"] == selected_invoice["id"]]
            if invoice_refunds:
                st.caption("سجل المبالغ المسترجعة")
                st.dataframe(
                    [{
                        "الدفعة": item["payment_id"],
                        "التاريخ": item["refund_date"],
                        "المبلغ": f"{item['amount']:,.2f} {selected_invoice['currency']}",
                        "المرجع": item["reference"] or "—",
                        "ملاحظة": item["note"],
                    } for item in invoice_refunds],
                    width="stretch", hide_index=True,
                )


def page_settings(company: Company) -> None:
    check_permission("settings.manage")
    st.header("الإعدادات والنسخ الاحتياطي")
    restore_notice = st.session_state.pop("backup_restore_notice", None)
    if restore_notice:
        st.success(restore_notice)
    s = company.settings
    preferences = load_ui_settings(s.db_path)

    st.subheader("إعدادات الشركة والواجهة")
    with st.form("ui_preferences"):
        company_name = st.text_input("اسم الشركة", value=preferences["company_name"], max_chars=100)
        language = st.selectbox(
            "لغة التفضيل",
            ["ar", "en"],
            index=["ar", "en"].index(preferences["language"] if preferences["language"] in {"ar", "en"} else "ar"),
            format_func=lambda value: "العربية" if value == "ar" else "English",
            help="حالياً محتوى الواجهة بالعربية؛ اختيار English يُحفظ كتفضيل تمهيداً لإضافة الترجمة.",
        )
        dark_mode = st.toggle("الوضع الليلي", value=preferences["dark_mode"])
        if st.form_submit_button("حفظ الإعدادات"):
            try:
                save_ui_settings({
                    "company_name": company_name,
                    "language": language,
                    "dark_mode": dark_mode,
                    "theme": preferences["theme"],
                }, s.db_path)
                st.success("تم حفظ الإعدادات. أعد تحميل الصفحة لتطبيق المظهر.")
                st.rerun()
            except (TypeError, ValueError) as exc:
                fail(exc)

    st.subheader("النسخ الاحتياطي")
    if st.button("إنشاء نسخة احتياطية الآن"):
        path = backup_mod.create_backup(s.db_path, s.backup_dir, s.backup_keep)
        st.success(f"تم الحفظ: {path.name}")
    backups = list(reversed(backup_mod.list_backups(s.backup_dir)))
    if backups:
        st.caption(f"عدد النسخ المحفوظة: {len(backups)} — آخرها: {backups[0].name}")
        st.markdown("**استعادة نسخة احتياطية**")
        backup_options = {path.name: path for path in backups}
        selected_backup_name = st.selectbox(
            "اختر النسخة المراد استعادتها", list(backup_options),
            key="selected_backup_restore",
        )
        selected_backup = backup_options[selected_backup_name]
        backup_info = None
        try:
            backup_info = backup_mod.inspect_backup(str(selected_backup))
            st.caption(
                f"الحجم: {backup_info['size_bytes']:,} بايت · "
                f"تاريخ النسخة: {backup_info['modified_at']} · "
                f"سلامة SQLite: {backup_info['integrity']}"
            )
            st.caption(f"الجداول الموجودة: {len(backup_info['tables'])}")
        except (FileNotFoundError, ValueError, OSError, sqlite3.Error) as exc:
            st.error(f"لا يمكن استخدام هذه النسخة: {exc}")

        st.warning(
            "الاستعادة ستستبدل قاعدة البيانات الحالية. ينشئ النظام أولاً نسخة أمان "
            "مستقلة من قاعدة البيانات الحالية ولا يحذفها."
        )
        confirmed = st.checkbox(
            "أؤكد استبدال قاعدة البيانات الحالية بهذه النسخة",
            key=f"confirm_restore_{selected_backup.name}",
            disabled=backup_info is None,
        )
        if st.button(
            "استعادة قاعدة البيانات",
            key="restore_selected_backup",
            type="primary",
            disabled=backup_info is None or not confirmed,
        ):
            try:
                safety_copy = backup_mod.restore_backup(str(selected_backup), s.db_path)
                safety_name = safety_copy.name if safety_copy else "لم تكن هناك قاعدة سابقة"
                st.session_state["backup_restore_notice"] = (
                    f"تمت الاستعادة من {selected_backup.name}. "
                    f"نسخة الأمان السابقة: {safety_name}."
                )
                get_company.clear()
                get_tasks.clear()
                get_dashboard_data.clear()
                st.rerun()
            except (FileNotFoundError, ValueError, OSError, sqlite3.Error) as exc:
                st.error(f"فشلت الاستعادة ولم يتم اعتماد النسخة: {exc}")
    else:
        st.info("لا توجد نسخ احتياطية متاحة للاستعادة.")

    st.subheader("صيانة قاعدة البيانات")
    st.caption("يعيد VACUUM بناء ملف SQLite ويستعيد الصفحات غير المستخدمة بعد الحذف. قد يستغرق وقتاً ويحتاج مساحة مؤقتة إضافية.")
    if st.button("تحسين وضغط قاعدة البيانات", type="secondary", key="vacuum_database"):
        try:
            company.db.vacuum()
            st.success("تم تحسين قاعدة البيانات واستعادة المساحة غير المستخدمة بنجاح.")
        except sqlite3.OperationalError as exc:
            st.error(f"تعذر ضغط قاعدة البيانات. قد تكون مستخدمة حالياً؛ أعد المحاولة لاحقاً. التفاصيل: {exc}")

    st.subheader("بيانات تجريبية")
    st.caption("تضيف 3 عملاء و3 مشاريع و3 مهام للتجربة، ولا تعمل إذا كان لديك عملاء مسبقاً.")
    if st.button("إدخال بيانات تجريبية"):
        if company.db.seed_demo():
            st.success("تمت إضافة البيانات التجريبية")
            st.rerun()
        else:
            st.warning("لديك عملاء مسبقاً، لم يتم إدخال شيء.")

    st.subheader("المسارات")
    st.code(f"قاعدة البيانات: {s.db_path}\nالسجلات: {s.log_dir}\nالنسخ الاحتياطية: {s.backup_dir}")



_PAGE_READ_PERMISSIONS = {
    "page_dashboard": "dashboard.read",
    "page_clients": "clients.read",
    "page_projects": "projects.read",
    "page_tasks": "tasks.read",
    "page_agents": "agents.read",
    "page_role_agents": "agents.read",
    "page_agent_runs": "agents.read",
    "show_intake_page": "tasks.read",
    "show_reconciliation_page": "finance.read",
    "page_finance": "finance.read",
    "show_logs_page": "logs.read",
    "show_audit_page": "audit.read",
    "show_users_page": "users.manage",
    "page_settings": "settings.manage",
}


def render_page(company: Company, page_function) -> None:
    """Apply shared page styling and enforce read access for direct page URLs."""
    preferences = load_ui_settings(company.settings.db_path)
    st.markdown(RTL_CSS, unsafe_allow_html=True)
    # Keep page rendering color-neutral; the shared theme owns the palette.
    st.markdown("""
    <div class="brand-header">
      <svg class="brand-mark" width="58" height="58" viewBox="0 0 120 120" role="img" aria-label="AICompanyOS geometric zellij logo">
        <rect x="8" y="8" width="104" height="104" rx="24" fill="#123f3a" stroke="#b38a45" stroke-width="4"/>
        <path d="M60 18 72 42 96 54 72 66 60 90 48 66 24 54 48 42Z" fill="none" stroke="#fffdf8" stroke-width="4" stroke-linejoin="round"/>
        <path d="M60 34 68 50 84 58 68 66 60 82 52 66 36 58 52 50Z" fill="#b38a45"/>
        <circle cx="60" cy="58" r="5" fill="#fffdf8"/>
      </svg>
      <div><div class="brand-name">{__COMPANY_NAME__}</div><div class="brand-tagline">AI Business Operating System · v{APP_VERSION}</div></div>
    </div><div class="brand-accent"></div>
    """.replace("{__COMPANY_NAME__}", html.escape(preferences["company_name"])).replace("{APP_VERSION}", APP_VERSION), unsafe_allow_html=True)
    try:
        required_permission = _PAGE_READ_PERMISSIONS.get(page_function.__name__)
        if required_permission:
            check_permission(required_permission)
        page_function(company)
    except PermissionDenied as exc:
        st.error(str(exc))
