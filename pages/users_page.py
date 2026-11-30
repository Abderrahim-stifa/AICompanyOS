"""إدارة المستخدمين والصلاحيات — admin-only Streamlit view."""
from __future__ import annotations

import streamlit as st

from core.auth import current_role
from core.auth_context import CurrentUser
from core.permissions import ROLE_LABELS_AR, ROLES, check
from core.users import MIN_PASSWORD_LENGTH, UserStore
from core.validator import ValidationError


def _role_label(role: str) -> str:
    return f"{ROLE_LABELS_AR.get(role, role)} ({role})"


def show_users_page(company) -> None:
    check("users.manage")
    store = UserStore(company.db)
    actor = CurrentUser.get_username()

    st.header("👤 المستخدمون والصلاحيات")

    users = store.list_users()
    if not store.has_active_admin():
        st.warning(
            "لا يوجد مدير نشط في قاعدة البيانات، فما زال الدخول بالحساب المشترك "
            "(متغيرات البيئة) يعمل. أنشئ حساب مدير؛ وعند وجوده يتوقف الحساب المشترك "
            "عن العمل ويصبح الدخول بالحسابات فقط."
        )

    st.subheader("الأدوار")
    st.markdown(
        "- **مدير النظام:** كل الصلاحيات بما فيها المستخدمون والإعدادات والمالية.\n"
        "- **مدير عمليات:** العملاء والمشاريع والمهام والوكلاء، قراءة المالية فقط.\n"
        "- **محاسب:** كتابة المالية، وقراءة بقية الأقسام.\n"
        "- **مشاهد فقط:** قراءة كل شيء ما عدا الإعدادات والمستخدمين."
    )

    st.subheader("الحسابات")
    if users:
        st.dataframe(
            [
                {
                    "المستخدم": u["username"],
                    "الدور": ROLE_LABELS_AR.get(u["role"], u["role"]),
                    "نشط": "نعم" if u["active"] else "لا",
                    "آخر دخول": u["last_login_at"] or "—",
                }
                for u in users
            ],
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.info("لا توجد حسابات بعد.")

    st.subheader("إضافة مستخدم")
    with st.form("add_user_form", clear_on_submit=True):
        username = st.text_input("اسم المستخدم", max_chars=50)
        password = st.text_input(
            f"كلمة المرور ({MIN_PASSWORD_LENGTH} أحرف على الأقل)", type="password"
        )
        role = st.selectbox("الدور", ROLES, format_func=_role_label)
        submitted = st.form_submit_button("إنشاء الحساب", type="primary")
    if submitted:
        try:
            store.create_user(username, password, role, actor=actor)
            st.success("تم إنشاء الحساب.")
            st.rerun()
        except (ValidationError, ValueError) as exc:
            st.error(str(exc))

    if not users:
        return

    st.subheader("تعديل حساب")
    by_name = {u["username"]: u for u in users}
    selected = by_name[st.selectbox("الحساب", list(by_name), key="manage_user_select")]
    is_self = selected["username"] == actor and current_role() is not None

    col_role, col_active = st.columns(2)
    with col_role:
        new_role = st.selectbox(
            "الدور الجديد", ROLES,
            index=ROLES.index(selected["role"]),
            format_func=_role_label,
            key=f"role_{selected['id']}",
        )
        if st.button("حفظ الدور", key=f"save_role_{selected['id']}"):
            try:
                store.set_role(selected["id"], new_role, actor=actor)
                st.rerun()
            except (ValidationError, LookupError) as exc:
                st.error(str(exc))
    with col_active:
        label = "تعطيل الحساب" if selected["active"] else "تفعيل الحساب"
        if st.button(label, key=f"toggle_{selected['id']}", disabled=is_self and bool(selected["active"])):
            try:
                store.set_active(selected["id"], not selected["active"], actor=actor)
                st.rerun()
            except (ValidationError, LookupError) as exc:
                st.error(str(exc))
        if is_self:
            st.caption("لا يمكنك تعطيل حسابك الحالي.")

    with st.form(f"password_form_{selected['id']}", clear_on_submit=True):
        new_password = st.text_input("كلمة مرور جديدة", type="password")
        if st.form_submit_button("تغيير كلمة المرور"):
            try:
                store.change_password(selected["id"], new_password, actor=actor)
                st.success("تم تغيير كلمة المرور.")
            except (ValidationError, LookupError) as exc:
                st.error(str(exc))
