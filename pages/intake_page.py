"""طابور المهام المقترحة — screen candidate paid tasks and approve them by hand."""
from __future__ import annotations

import streamlit as st

from core.auth_context import CurrentUser
from core.intake import IntakeStore
from core.permissions import get_role, has_permission
from core.validator import CURRENCIES, ValidationError

STATUS_AR = {"pending": "بانتظار المراجعة", "approved": "موافق عليها",
             "rejected": "مرفوضة", "converted": "تحولت لمهام"}


def show_intake_page(company) -> None:
    store = IntakeStore(company.db, company.settings.default_currency)
    actor = CurrentUser.get_username()
    role = get_role()
    can_review = role is None or has_permission(role, "intake.write")
    can_convert = role is None or has_permission(role, "tasks.write")

    st.header("📥 طابور المهام المقترحة")
    st.caption("ألصق أو استورد مهاماً مدفوعة وجدتها بنفسك. يفحصها النظام محلياً (تصنيف وتقدير ملاءمة "
               "وتنبيهات مخاطر قانونية) ولا ينفّذ شيئاً: لا تتحول لمهمة إلا بموافقتك الصريحة. "
               "التنبيهات استشارية وقد تخطئ؛ القرار لك ولشروط المنصة والقانون.")

    if can_review:
        with st.expander("إضافة عنصر", expanded=False):
            with st.form("intake_add", clear_on_submit=True):
                title = st.text_input("العنوان", max_chars=200)
                description = st.text_area("الوصف", max_chars=4000)
                left, mid, right = st.columns(3)
                price = left.text_input("السعر (اختياري)")
                currency = mid.selectbox("العملة", CURRENCIES)
                source = right.text_input("المصدر", placeholder="خمسات، مستقل…")
                url = st.text_input("الرابط (اختياري)")
                if st.form_submit_button("إضافة للطابور", type="primary"):
                    try:
                        store.add_item({"title": title, "description": description, "price": price,
                                        "currency": currency, "source": source, "url": url}, actor=actor)
                        st.success("أُضيف للطابور.")
                        st.rerun()
                    except ValidationError as exc:
                        st.error(str(exc))
        with st.expander("استيراد CSV"):
            st.caption("الأعمدة: title (مطلوب)، description، price، currency، url، source.")
            upload = st.file_uploader("ملف CSV", type=["csv", "txt"], key="intake_upload")
            if upload is not None and st.button("استيراد", key="intake_import"):
                try:
                    result = store.import_csv(upload.getvalue().decode("utf-8-sig"), actor=actor)
                    st.success(f"أُضيف {result['added']} وتُخطي {result['skipped_duplicates']} مكرراً.")
                    st.rerun()
                except UnicodeDecodeError:
                    st.error("الملف ليس بترميز UTF-8.")
                except ValidationError as exc:
                    st.error(str(exc))

    status = st.radio("عرض", list(STATUS_AR), horizontal=True, format_func=STATUS_AR.get,
                      key="intake_status")
    items = store.list_items(status)
    if not items:
        st.info("لا توجد عناصر في هذه الحالة.")
        return

    st.dataframe([{
        "الرقم": i["id"], "الملاءمة": i["fit_score"], "العنوان": i["title"], "الفئة": i["category"],
        "السعر": "—" if i["offered_price"] is None else f"{i['offered_price']:,.2f} {i['currency']}",
        "المصدر": i["source"] or "—", "مخاطر": len(i["risk_flags"]),
    } for i in items], hide_index=True, width="stretch")

    chosen = st.selectbox("اختر عنصراً", [i["id"] for i in items], key="intake_pick",
                          format_func=lambda n: next(f"#{i['id']} · {i['title']}" for i in items if i["id"] == n))
    item = store.get_item(chosen)
    st.write(f"**{item['title']}**")
    if item["description"]:
        st.write(item["description"])
    if item["url"]:
        st.write(item["url"])  # shown as text, never auto-opened
    for flag in item["risk_flags"]:
        st.warning(f"⚠️ {flag['reason']} — «{flag['matched']}»")
    if item["decision_note"]:
        st.caption(f"ملاحظة القرار: {item['decision_note']}")

    if not can_review:
        return
    note = st.text_input("ملاحظة القرار", key=f"intake_note_{chosen}")
    acknowledged = True
    if item["risk_flags"] and item["status"] in ("pending", "rejected"):
        acknowledged = st.checkbox("راجعت التنبيهات وأتحمل مسؤولية الموافقة", key=f"intake_ack_{chosen}")
    a, b, c = st.columns(3)
    try:
        if item["status"] in ("pending", "rejected") and a.button(
                "موافقة", key=f"ap_{chosen}", disabled=not acknowledged):
            store.approve(chosen, note, actor=actor, acknowledge_risks=acknowledged)
            st.rerun()
        if item["status"] in ("pending", "approved") and b.button("رفض", key=f"rj_{chosen}"):
            store.reject(chosen, note, actor=actor)
            st.rerun()
        if item["status"] == "approved" and can_convert and c.button(
                "تحويل إلى مهمة", key=f"cv_{chosen}", type="primary"):
            task = store.convert_to_task(chosen, company.add_task_analyzed, actor=actor)
            st.success(f"أُنشئت المهمة #{task['id']}.")
            st.rerun()
    except (ValidationError, LookupError, ValueError) as exc:
        st.error(str(exc))
