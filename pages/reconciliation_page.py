"""التسوية البنكية — import a bank statement and match it to payments, refunds and ledger."""
from __future__ import annotations

import streamlit as st

from core.auth_context import CurrentUser
from core.permissions import get_role, has_permission
from core.reconciliation import ReconciliationStore
from core.validator import CURRENCIES, ValidationError

STATUS_AR = {"unmatched": "غير مسوّى", "matched": "مسوّى", "ignored": "متجاهل"}
KIND_AR = {"payment": "دفعة", "refund": "إرجاع", "ledger": "قيد"}


def _err(exc: Exception) -> None:
    st.error(str(exc))


def show_reconciliation_page(company) -> None:
    store = ReconciliationStore(company.db)
    actor = CurrentUser.get_username()
    can_write = has_permission(get_role(), "finance.write") or get_role() is None

    st.header("🏦 التسوية البنكية")
    st.caption("طابق كشف الحساب البنكي مع الدفعات والإرجاعات والقيود. المطابقة تتطلب تساوي المبلغ "
               "والعملة والاتجاه تماماً؛ الفروقات مثل الرسوم تُقيَّد كعملية مستقلة.")

    summary = store.summary()["groups"]
    if summary:
        cols = st.columns(min(len(summary), 4))
        for col, group in zip(cols, summary):
            col.metric(f"{STATUS_AR[group['status']]} ({group['currency']})", group["lines"],
                       help=f"داخل {group['money_in']:,.2f} / خارج {group['money_out']:,.2f}")

    if can_write:
        with st.expander("استيراد كشف حساب (CSV)", expanded=not summary):
            st.caption("الأعمدة: date وamount (أو debit/credit) واختيارياً description وreference. "
                       "التاريخ بصيغة YYYY-MM-DD أو DD/MM/YYYY. إعادة استيراد نفس الملف آمنة.")
            currency = st.selectbox("عملة الكشف", CURRENCIES, key="bank_currency")
            upload = st.file_uploader("ملف CSV", type=["csv", "txt"], key="bank_upload")
            if upload is not None and st.button("استيراد", type="primary", key="bank_import"):
                try:
                    text = upload.getvalue().decode("utf-8-sig")
                    result = store.import_statement(text, currency, actor=actor)
                    st.success(f"تم استيراد {result['imported']} سطراً، وتخطي "
                               f"{result['skipped_duplicates']} مكرراً.")
                    st.rerun()
                except UnicodeDecodeError:
                    st.error("الملف ليس بترميز UTF-8.")
                except (ValidationError, ValueError) as exc:
                    _err(exc)
        if st.button("مطابقة تلقائية للحالات الواضحة", key="bank_auto"):
            result = store.auto_match(actor=actor)
            st.success(f"تمت مطابقة {result['matched']} سطراً. المتبقي: {result['still_unmatched']}.")
            st.rerun()

    status = st.radio("عرض", ["unmatched", "matched", "ignored"], horizontal=True,
                      format_func=lambda s: STATUS_AR[s], key="bank_status")
    lines = store.list_lines(status=status)
    if not lines:
        st.info("لا توجد أسطر في هذه الحالة.")
    else:
        st.dataframe([{
            "الرقم": l["id"], "التاريخ": l["line_date"], "الوصف": l["description"],
            "المبلغ": f"{l['amount']:,.2f} {l['currency']}", "المرجع": l["reference"] or "—",
        } for l in lines], hide_index=True, width="stretch")

        chosen = st.selectbox("اختر سطراً", [l["id"] for l in lines], key="bank_line",
                              format_func=lambda i: next(
                                  f"#{l['id']} · {l['line_date']} · {l['amount']:,.2f} {l['currency']}"
                                  for l in lines if l["id"] == i))
        line = store.get_line(chosen)
        if line["status"] == "unmatched":
            suggestions = store.suggest_matches(chosen)
            if suggestions:
                st.write("اقتراحات المطابقة:")
                for item in suggestions:
                    left, right = st.columns([4, 1])
                    left.write(f"{KIND_AR[item['kind']]} #{item['id']} — {item['label']} · "
                               f"{item['date']} · فرق {item['day_gap']} يوم"
                               + (" · المرجع متطابق" if item["reference_match"] else ""))
                    if can_write and right.button("تأكيد", key=f"m_{chosen}_{item['kind']}_{item['id']}"):
                        try:
                            store.confirm_match(chosen, item["kind"], item["id"], actor=actor)
                            st.rerun()
                        except (ValidationError, LookupError) as exc:
                            _err(exc)
            else:
                st.info("لا يوجد بند مطابق بنفس المبلغ والعملة.")
            if can_write:
                note = st.text_input("ملاحظة (رسوم، فوائد، سبب التجاهل…)", key=f"note_{chosen}")
                book, ign = st.columns(2)
                if book.button("قيد كعملية جديدة ومطابقتها", key=f"book_{chosen}"):
                    try:
                        store.book_line(chosen, note, actor=actor)
                        st.rerun()
                    except (ValidationError, LookupError, ValueError) as exc:
                        _err(exc)
                if ign.button("تجاهل السطر", key=f"ign_{chosen}"):
                    try:
                        store.ignore_line(chosen, note, actor=actor)
                        st.rerun()
                    except (ValidationError, LookupError, ValueError) as exc:
                        _err(exc)
        elif can_write:
            action = (store.unmatch if line["status"] == "matched" else store.unignore_line)
            if st.button("إلغاء المطابقة" if line["status"] == "matched" else "إلغاء التجاهل",
                         key=f"undo_{chosen}"):
                try:
                    action(chosen, actor=actor)
                    st.rerun()
                except (ValidationError, LookupError) as exc:
                    _err(exc)

    with st.expander("بنود الدفاتر بلا سطر بنكي (مثل شيك لم يُصرف)"):
        from datetime import date
        today = date.today()
        period = st.date_input("الفترة", value=(today.replace(day=1), today), key="bank_unrec_period")
        if isinstance(period, tuple) and len(period) == 2:
            items = store.unreconciled_book_items(period[0].isoformat(), period[1].isoformat())
            if items:
                st.dataframe([{"النوع": KIND_AR[i["kind"]], "الرقم": i["id"], "التاريخ": i["date"],
                               "المبلغ": f"{i['amount']:,.2f} {i['currency']}", "البيان": i["label"]}
                              for i in items], hide_index=True, width="stretch")
            else:
                st.success("كل بنود الفترة مطابقة لكشف البنك.")
