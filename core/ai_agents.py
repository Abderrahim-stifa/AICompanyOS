"""Seven role-based AICompanyOS agents.

This first release is deterministic and offline: it produces structured working
plans from templates and keyword rules. It does not claim to be an LLM.
"""
from __future__ import annotations

AGENTS = {
    "ceo": {
        "name": "CEO Agent",
        "name_ar": "وكيل المدير التنفيذي",
        "purpose": "تحديد الهدف والأولوية وتوزيع المسؤوليات.",
    },
    "research": {
        "name": "Research Agent",
        "name_ar": "وكيل البحث",
        "purpose": "تحديد المعلومات المطلوبة وخطة جمعها والتحقق منها.",
    },
    "consultant": {
        "name": "Consultant Agent",
        "name_ar": "وكيل الاستشارات",
        "purpose": "تحويل الطلب إلى خطة عمل ومخرجات قابلة للقياس.",
    },
    "engineer": {
        "name": "Engineer Agent",
        "name_ar": "وكيل الهندسة",
        "purpose": "اقتراح تصميم تقني وخطوات تنفيذ واختبار.",
    },
    "marketing": {
        "name": "Marketing Agent",
        "name_ar": "وكيل التسويق",
        "purpose": "إعداد التموضع والرسائل والقنوات وخطة الإطلاق.",
    },
    "accountant": {
        "name": "Accountant Agent",
        "name_ar": "وكيل المحاسبة",
        "purpose": "تنظيم التكاليف والإيرادات ومؤشرات الربحية.",
    },
    "market_analyst": {
        "name": "Market Analyst Agent",
        "name_ar": "وكيل تحليل السوق",
        "purpose": "بناء إطار لتحليل العملاء والمنافسين والطلب.",
    },
}

COMMON = [
    "تأكيد الهدف والنطاق قبل بدء التنفيذ.",
    "تحديد المسؤول والموعد النهائي لكل خطوة.",
    "توثيق الافتراضات والمخاطر والنتيجة المتوقعة.",
]

def run_agent(agent_key: str, brief: str, provider=None) -> dict:
    """Return a transparent, deterministic work plan for one of the seven roles."""
    if agent_key not in AGENTS:
        raise ValueError("وكيل غير معروف")
    brief = (brief or "").strip()
    if len(brief) < 5:
        raise ValueError("أدخل وصفاً واضحاً للمهمة (5 أحرف على الأقل).")

    plans = {
        "ceo": (
            "قرار تنفيذي أولي",
            ["الأولوية المقترحة: متوسطة إلى أن يتم تأكيد الموعد والأثر التجاري.",
             "تعيين مالك للمهمة واعتماد معيار واضح للنجاح.",
             "توزيع التحليل على البحث والاستشارات، ثم التنفيذ على الهندسة أو التسويق حسب طبيعة الطلب.",
             "مراجعة الميزانية والمخاطر قبل الموافقة النهائية."],
            ["ما النتيجة التجارية المطلوبة؟", "ما الموعد النهائي؟", "من صاحب الموافقة النهائية؟"],
        ),
        "research": (
            "خطة بحث وتحقق",
            ["صياغة 3 إلى 5 أسئلة بحث مرتبطة مباشرة بالطلب.",
             "جمع معلومات من مصادر أولية موثوقة وحديثة، مع تسجيل روابطها وتواريخها.",
             "مقارنة النتائج والتحقق من أي معلومة متعارضة بمصدر مستقل.",
             "تقديم ملخص للنتائج مع فصل الحقائق عن الافتراضات."],
            ["ما السوق أو النطاق الجغرافي؟", "ما الفترة الزمنية المطلوبة؟", "هل توجد مصادر أو منافسون محددون؟"],
        ),
        "consultant": (
            "خطة استشارية",
            ["تفكيك الطلب إلى أهداف ومخرجات قابلة للتسليم.",
             "تحديد الوضع الحالي والفجوة بينه وبين النتيجة المطلوبة.",
             "اقتراح مراحل التنفيذ والموارد والاعتماديات.",
             "اعتماد مؤشرات قياس الأداء ومعايير قبول كل مخرج."],
            ["كيف سيُقاس النجاح؟", "ما القيود الأساسية: الوقت أو الميزانية أو الموارد؟"],
        ),
        "engineer": (
            "خطة هندسية أولية",
            ["تحديد المتطلبات الوظيفية وغير الوظيفية وحالات الاستخدام.",
             "اقتراح بنية بسيطة قابلة للتوسع مع فصل الواجهة ومنطق الأعمال والتخزين.",
             "تنفيذ نموذج أولي صغير ثم إضافة الاختبارات والتحقق من المدخلات.",
             "توثيق الإعداد والتشغيل والنسخ الاحتياطي ومخاطر الأمان قبل النشر."],
            ["ما المنصة أو التقنية المفروضة؟", "هل توجد أنظمة أو واجهات API يجب التكامل معها؟", "ما متطلبات الأمان والأداء؟"],
        ),
        "marketing": (
            "خطة تسويق وإطلاق",
            ["تحديد الجمهور المستهدف ومشكلته والميزة التنافسية.",
             "صياغة عرض قيمة ورسالة رئيسية قابلة للاختبار.",
             "اختيار القنوات وفق الجمهور والميزانية، لا وفق عدد القنوات فقط.",
             "إعداد محتوى الإطلاق وقياس الوصول والتحويل وتكلفة اكتساب العميل."],
            ["من العميل المثالي؟", "ما العرض والسعر؟", "ما الميزانية والقنوات المتاحة؟"],
        ),
        "accountant": (
            "إطار مالي أولي",
            ["حصر التكاليف الثابتة والمتغيرة وتحديد العملة والفترة المحاسبية.",
             "تسجيل الإيرادات عند تحققها وربطها بالعميل أو المشروع عند الإمكان.",
             "حساب هامش الربح والتدفق النقدي ومقارنة الفعلي بالميزانية.",
             "عدم اعتماد أي مبلغ تقديري كعملية مالية فعلية قبل إدخال مستند أو تأكيد."],
            ["ما العملة والفترة؟", "ما التكاليف والإيرادات المؤكدة؟", "هل توجد فواتير أو مستندات داعمة؟"],
        ),
        "market_analyst": (
            "إطار تحليل السوق",
            ["تحديد حجم الشريحة المستهدفة ومعدل نموها ومحددات الطلب.",
             "إعداد قائمة منافسين ومقارنة عروضهم وأسعارهم وقنواتهم.",
             "تحليل نقاط القوة والضعف والفرص والتهديدات.",
             "اختبار الفرضيات بمقابلات العملاء أو بيانات سوق موثوقة قبل اتخاذ القرار."],
            ["ما المنتج أو القطاع؟", "ما البلد أو المنطقة المستهدفة؟", "من المنافسون المعروفون؟"],
        ),
    }
    title, steps, questions = plans[agent_key]
    try:
        from core.llm_provider import create_supervised_plan, ProviderError
        role_name = AGENTS[agent_key]["name_ar"]
        draft = create_supervised_plan(
            f"الدور المطلوب: {role_name}\nالغرض: {AGENTS[agent_key]['purpose']}\n"
            f"المهمة: {brief}\nأنتج خطة عملية مفصلة ومحددة للوكيل دون تنفيذ أي إجراء.",
            provider,
        )
        if draft["provider"] != "offline" or provider is not None:
            title = draft["summary"][:200]
            steps = draft["deliverables"]
            questions = draft["questions"]
            return {
                "agent": role_name,
                "purpose": AGENTS[agent_key]["purpose"],
                "brief": brief,
                "title": title,
                "steps": steps,
                "questions": questions,
                "common": COMMON,
                "mode": draft["mode"],
                "provider": draft["provider"],
                "model": draft["model"],
                "generation_metadata": {
                    "provider": draft["provider"],
                    "model": draft["model"],
                    "mode": draft["mode"],
                    "verification": "not_verified",
                    "fallback_reason": draft.get("fallback_reason"),
                },
                "notice": draft["notice"],
            }
    except (ProviderError, ValueError):
        pass
    return {
        "agent": AGENTS[agent_key]["name_ar"],
        "purpose": AGENTS[agent_key]["purpose"],
        "brief": brief,
        "title": title,
        "steps": steps,
        "questions": questions,
        "common": COMMON,
        "mode": "Rule-based / Offline",
        "notice": "هذه مخرجات أولية مولّدة بقواعد وقوالب محلية؛ ليست بحثاً مباشراً ولا استنتاجاً من نموذج لغوي. راجع المعلومات قبل اعتماد القرار.",
    }
