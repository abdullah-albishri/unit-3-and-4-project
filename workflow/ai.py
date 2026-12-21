"""Small, failure-tolerant helpers for the optional Claude assistant."""

import json
import re

import requests
from django.conf import settings


def _ask_claude(system, user_text, max_tokens=500):
    if not settings.AI_API_KEY:
        return None
    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": settings.AI_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": settings.AI_MODEL, "max_tokens": max_tokens, "system": system,
                  "messages": [{"role": "user", "content": user_text}]}, timeout=20,
        )
        response.raise_for_status()
        return "\n".join(part["text"] for part in response.json().get("content", []) if part.get("type") == "text")
    except Exception:
        return None


def _extract_json(text):
    if not text:
        return None
    match = re.search(r"\{.*?\}", text, re.DOTALL)
    if not match:
        return None
    try:
        result = json.loads(match.group())
        return result if isinstance(result, dict) else None
    except (ValueError, TypeError):
        return None


def _fallback(text):
    normalized = text.casefold()
    if any(word in normalized for word in ("إجازة", "اجازة", "اجازه", "غياب")):
        type_ = "leave"
    elif any(word in normalized for word in ("شهادة", "شهاده", "تعريف", "راتب", "خطاب")):
        type_ = "certificate"
    else:
        type_ = "it"
    urgent = any(word in normalized for word in ("بكرة", "بكره", "اليوم", "عاجل", "ضروري", "مستعجل", "الحين"))
    title = re.split(r"[.!؟\n]", text.strip(), maxsplit=1)[0][:80] or "طلب جديد"
    return {"type": type_, "priority": "high" if urgent else "normal", "title": title, "question": "", "used_ai": False}


def classify_request(text):
    fallback = _fallback(text)
    system = "أنت مساعد داخلي في شركة سعودية. أعد JSON فقط بالمفاتيح type وpriority وtitle وquestion. type واحدة من leave أو it أو certificate. الإجازة والغياب leave، الشهادات والتعريفات certificate، والمشاكل التقنية it. اجعل الأولوية high عند قرب موعد أو تعطل العمل، وإلا normal أو low. اكتب عنواناً عربياً رسمياً قصيراً أقل من 80 حرفاً وسؤالاً واحداً مفيداً أو نصاً فارغاً."
    result = _extract_json(_ask_claude(system, text, 300))
    if not result:
        return fallback
    if result.get("type") not in {"leave", "it", "certificate"}:
        result["type"] = fallback["type"]
    if result.get("priority") not in {"low", "normal", "high"}:
        result["priority"] = fallback["priority"]
    result["title"] = str(result.get("title") or fallback["title"]).strip()[:80]
    result["question"] = str(result.get("question") or "").strip()[:300]
    result["used_ai"] = True
    return result


def summarize(messages, for_user):
    visible = [str(message) for message in messages][-30:]
    prompt = "لخص المحادثة بثلاث نقاط عربية قصيرة. اجعل النقطة الأخيرة تبدأ بـ المطلوب منك:. لا تذكر معلومات غير موجودة. أعد JSON فقط بمفتاح points، وقيمته قائمة من ثلاثة نصوص."
    result = _extract_json(_ask_claude(prompt, "\n".join(visible), 300))
    points = result.get("points") if result else None
    if not isinstance(points, list) or len(points) != 3 or not all(isinstance(item, str) for item in points):
        points = visible[-3:] or ["لا توجد رسائل كافية للتلخيص."]
        points = (points + ["لا توجد تفاصيل إضافية."] * 3)[:3]
        points[2] = "المطلوب منك: " + points[2]
        return {"points": points, "used_ai": False}
    points[2] = points[2] if points[2].startswith("المطلوب منك:") else "المطلوب منك: " + points[2]
    return {"points": points, "used_ai": True}


def suggest_reply(messages, for_user):
    visible = [str(message) for message in messages][-30:]
    prompt = "اكتب رداً عربياً قصيراً ومناسباً للمحادثة. أعد JSON بمفتاح reply فقط."
    result = _extract_json(_ask_claude(prompt, "\n".join(visible), 200))
    if result and isinstance(result.get("reply"), str) and result["reply"].strip():
        return {"reply": result["reply"].strip(), "used_ai": True}
    return {"reply": "تمام، وصلتني. بشيك عليها وأرد عليك اليوم إن شاء الله.", "used_ai": False}
