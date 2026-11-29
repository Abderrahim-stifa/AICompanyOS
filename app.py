"""AICompanyOS — lightweight authenticated Streamlit multipage entrypoint."""
from __future__ import annotations

import streamlit as st

from core import backup as backup_mod
from core.auth import check_password, logout
from core.auth_context import CurrentUser
from core.permissions import (
    ROLE_LABELS_AR, can_view_page, has_permission, set_role, set_role_resolver,
)
from core.page_views import get_company, get_dashboard_data, invalidate_task_caches
from core.ui_helpers import notify_and_refresh
from core.validator import ValidationError
from core.ui_theme import apply_custom_theme


st.set_page_config(
    page_title="AICompanyOS",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Shared design system is applied before authentication and page rendering.
apply_custom_theme()
if not check_password():
    st.stop()

CurrentUser.set_username(st.session_state.get("username", "system"))
# The role is re-applied on every script run so service-layer permission checks
# always reflect the signed-in account (and never leak between sessions).
ROLE = CurrentUser.get_role()
if ROLE is None:
    st.error("تعذر تحديد صلاحيات الحساب. أعد تسجيل الدخول.")
    logout()
    st.stop()
set_role_resolver(CurrentUser.get_role)
set_role(ROLE)
company = get_company()
backup_mod.auto_backup_if_needed(company.settings.db_path, company.settings.backup_dir)

# Group related destinations so the sidebar stays short and predictable.
# Each entry is (permission page key, page); pages the role cannot view are hidden.
_NAVIGATION = {
    "الرئيسية": [
        ("dashboard", st.Page("pages/dashboard.py", title="لوحة التحكم", icon="📊", default=True)),
    ],
    "إدارة الشركة": [
        ("clients", st.Page("pages/clients.py", title="العملاء", icon="👥")),
        ("projects", st.Page("pages/projects.py", title="المشاريع", icon="📂")),
        ("tasks", st.Page("pages/tasks.py", title="المهام", icon="✅")),
        ("intake", st.Page("pages/intake.py", title="طابور المهام المقترحة", icon="📥")),
    ],
    "الذكاء الاصطناعي": [
        ("agents", st.Page("pages/agents.py", title="الوكلاء", icon="🤖")),
        ("role_agents", st.Page("pages/role_agents.py", title="الوكلاء السبعة", icon="🧠")),
        ("request_planner", st.Page("pages/request_planner.py", title="الطلبات متعددة التخصصات", icon="🧩")),
        ("deliverables", st.Page("pages/deliverables.py", title="مساحات العمل والمخرجات", icon="📦")),
        ("agent_runs", st.Page("pages/agent_runs.py", title="موافقات تشغيل الوكلاء", icon="🧾")),
    ],
    "المالية والسجلات": [
        ("finance", st.Page("pages/finance.py", title="الحسابات", icon="💰")),
        ("reconciliation", st.Page("pages/reconciliation.py", title="التسوية البنكية", icon="🏦")),
        ("logs", st.Page("pages/logs.py", title="سجل الأنشطة", icon="📜")),
        ("audit", st.Page("pages/audit.py", title="سجل التعديلات", icon="🧾")),
    ],
    "النظام": [
        ("users", st.Page("pages/users.py", title="المستخدمون", icon="👤")),
        ("settings", st.Page("pages/settings.py", title="الإعدادات", icon="⚙️")),
    ],
}
navigation = st.navigation(
    {
        group: [page for key, page in entries if can_view_page(ROLE, key)]
        for group, entries in _NAVIGATION.items()
        if any(can_view_page(ROLE, key) for key, _ in entries)
    },
    position="sidebar",
    expanded=True,
)


@st.dialog("إجراء سريع")
def quick_action_dialog() -> None:
    """Create a task or client from any page without changing navigation."""
    company = get_company()
    allowed_actions = [
        label for label, permission in (
            ("إضافة مهمة", "tasks.write"), ("إضافة عميل", "clients.write"),
        ) if has_permission(ROLE, permission)
    ]
    action = st.radio(
        "نوع الإجراء", allowed_actions, horizontal=True, key="quick_action_type",
    )

    if action == "إضافة مهمة":
        with st.form("quick_add_task_form", clear_on_submit=True):
            title = st.text_input("عنوان المهمة", max_chars=200)
            description = st.text_area("الوصف", max_chars=5000)
            price = st.number_input("القيمة", min_value=0.0, step=1.0)
            submitted = st.form_submit_button("تحليل وحفظ المهمة", type="primary")
        if submitted:
            try:
                if not title.strip():
                    st.error("أدخل عنوان المهمة.")
                    return
                task = company.add_task_analyzed(
                    {
                        "title": title,
                        "description": description,
                        "source": "quick_action",
                        "price": price,
                        "currency": company.settings.default_currency,
                    },
                    user_name=CurrentUser.get_username(),
                )
                invalidate_task_caches()
                notify_and_refresh(
                    f"تم إنشاء المهمة. الفئة: {task['category']}، "
                    f"الأولوية: {task['priority']}."
                )
            except (ValidationError, LookupError, ValueError) as exc:
                st.error(str(exc))
    else:
        with st.form("quick_add_client_form", clear_on_submit=True):
            name = st.text_input("اسم العميل", max_chars=150)
            email = st.text_input("البريد الإلكتروني (اختياري)")
            phone = st.text_input("الهاتف (اختياري)", max_chars=30)
            submitted = st.form_submit_button("حفظ العميل", type="primary")
        if submitted:
            try:
                company.add_client(
                    {"name": name, "email": email, "phone": phone},
                    user_name=CurrentUser.get_username(),
                )
                get_dashboard_data.clear()
                notify_and_refresh("تمت إضافة العميل بنجاح.")
            except (ValidationError, LookupError, ValueError) as exc:
                st.error(str(exc))


with st.sidebar:
    st.image("assets/aicompanyos-logo.svg", width=64)
    st.markdown("**AICompanyOS**")
    st.caption("منصة ذكية لإدارة وتشغيل الأعمال")
    st.divider()
    st.caption(f"المستخدم: {CurrentUser.get_username()} · {ROLE_LABELS_AR.get(ROLE, ROLE)}")
    if (has_permission(ROLE, "tasks.write") or has_permission(ROLE, "clients.write")) \
            and st.button("إجراء سريع", use_container_width=True, type="primary"):
        quick_action_dialog()
    if st.button("تسجيل الخروج", use_container_width=True, type="secondary"):
        logout()
        st.rerun()
    st.divider()
    st.caption("© 2026 Abderrahim Stifa · جميع الحقوق محفوظة")

navigation.run()

st.markdown(
    "<div class='app-footer'>AICompanyOS · © 2026 Abderrahim Stifa · جميع الحقوق محفوظة</div>",
    unsafe_allow_html=True,
)
