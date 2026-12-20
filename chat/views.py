"""Chat: conversation list, one conversation, sending and live polling."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import employee_required
from accounts.utils import company_of

from .forms import GroupForm, MessageForm
from .models import Conversation, Message, mark_read, with_unread


def my_conversations(request):
    convs = (
        request.user.conversations.filter(company=company_of(request))
        .prefetch_related(Prefetch("participants", queryset=get_user_model().objects.select_related("employee")))
    )
    return with_unread(convs, request.user)


def get_conversation(request, pk):
    return get_object_or_404(my_conversations(request), pk=pk)


def message_json(message, user):
    return {
        "id": message.pk,
        "sender": message.sender.get_full_name() or message.sender.email,
        "initial": (message.sender.get_full_name() or message.sender.email)[:1].upper(),
        "text": message.text,
        "time": timezone.localtime(message.created_at).strftime("%H:%M"),
        "date": timezone.localtime(message.created_at).strftime("%Y-%m-%d"),
        "mine": message.sender_id == user.pk,
    }


def conversation_rows(request, convs):
    rows = []
    for conv in convs:
        last = conv.last_message()
        others = [p for p in conv.participants.all() if p.pk != request.user.pk]
        rows.append({
            "conv": conv,
            "title": conv.title_for(request.user) or "أنا",
            "initial": (conv.name if conv.is_group else (others[0].get_full_name() or others[0].email) if others else "؟")[:1],
            "last": last,
            "subtitle": (others[0].employee.job_title or others[0].employee.get_role_display()) if (others and not conv.is_group and hasattr(others[0], "employee")) else f"{len(others) + 1} أعضاء",
        })
    return rows


@employee_required
def chat_home(request, pk=None):
    convs = list(my_conversations(request))
    conversation = None
    context = {}
    if pk is not None:
        conversation = get_conversation(request, pk)
        mark_read(conversation, request.user)
        conversation.has_unread = False
        for conv in convs:
            if conv.pk == conversation.pk:
                conv.has_unread = False
        chat_messages = list(conversation.messages.select_related("sender").order_by("-created_at", "-pk")[:200])[::-1]
        context.update({
            "conversation": conversation,
            "title": conversation.title_for(request.user),
            "chat_messages": chat_messages,
            "last_id": chat_messages[-1].pk if chat_messages else 0,
            "members": conversation.participants.select_related("employee").order_by("first_name"),
        })

    # People I can start a direct chat with
    people = (
        get_user_model().objects.filter(employee__company=company_of(request), is_active=True)
        .exclude(pk=request.user.pk).select_related("employee", "employee__department").order_by("first_name")
    )
    context.update({
        "rows": conversation_rows(request, convs),
        "people": people,
        "active_pk": pk,
    })
    return render(request, "chat/chat.html", context)


@employee_required
@require_POST
def send_message(request, pk):
    conversation = get_conversation(request, pk)
    form = MessageForm(request.POST)
    wants_json = request.headers.get("x-requested-with") == "fetch"
    if not form.is_valid():
        if wants_json:
            return JsonResponse({"ok": False, "error": "الرسالة فاضية."}, status=400)
        messages.error(request, "الرسالة فاضية.")
        return redirect("chat:conversation", pk=pk)

    message = Message.objects.create(conversation=conversation, sender=request.user, text=form.cleaned_data["text"])
    mark_read(conversation, request.user)
    if wants_json:
        return JsonResponse({"ok": True, "message": message_json(message, request.user)})
    return redirect("chat:conversation", pk=pk)


@employee_required
def poll_messages(request, pk):
    """New messages after ?after=<id>, for the open conversation."""
    conversation = get_conversation(request, pk)
    after = request.GET.get("after", "0")
    after = int(after) if after.isdigit() else 0
    new = list(conversation.messages.filter(pk__gt=after).select_related("sender")[:100])
    if new:
        mark_read(conversation, request.user)
    return JsonResponse({"messages": [message_json(m, request.user) for m in new]})


@employee_required
@require_POST
def start_direct(request):
    """Open the 1-to-1 conversation with a colleague, creating it the first time."""
    company = company_of(request)
    other = get_object_or_404(
        get_user_model(), pk=request.POST.get("user_id") or 0, employee__company=company, is_active=True
    )
    if other.pk == request.user.pk:
        messages.error(request, "اختر زميل غيرك.")
        return redirect("chat:list")

    # A 1-to-1 conversation that has exactly the two of us
    existing = next(
        (
            conv for conv in Conversation.objects.filter(company=company, is_group=False, participants=request.user)
            .filter(participants=other).prefetch_related("participants")
            if len(conv.participants.all()) == 2
        ),
        None,
    )
    if existing:
        return redirect("chat:conversation", pk=existing.pk)

    with transaction.atomic():
        conversation = Conversation.objects.create(company=company)
        conversation.participants.add(request.user, other)
    return redirect("chat:conversation", pk=conversation.pk)


@employee_required
def new_group(request):
    company = company_of(request)
    initial = {}
    if request.GET.get("department", "").isdigit():
        # "Group chat for this department" from the department page
        department = company.departments.filter(pk=request.GET["department"]).first()
        if department:
            initial = {
                "name": f"قسم {department.name}",
                "participants": get_user_model().objects.filter(employee__department=department).exclude(pk=request.user.pk),
            }
    form = GroupForm(request.POST or None, company=company, me=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            conversation = Conversation.objects.create(company=company, is_group=True, name=form.cleaned_data["name"])
            conversation.participants.add(request.user, *form.cleaned_data["participants"])
            Message.objects.create(
                conversation=conversation, sender=request.user,
                text=f"أنشأ {request.user.get_full_name() or request.user.email} المجموعة 👋",
            )
        messages.success(request, "أنشأنا المجموعة.")
        return redirect("chat:conversation", pk=conversation.pk)
    return render(request, "chat/group_form.html", {"form": form})


@employee_required
@require_POST
def leave_group(request, pk):
    conversation = get_conversation(request, pk)
    if not conversation.is_group:
        messages.error(request, "ما تقدر تطلع من محادثة خاصة.")
        return redirect("chat:conversation", pk=pk)
    conversation.participants.remove(request.user)
    messages.success(request, f"طلعت من «{conversation.name}».")
    return redirect("chat:list")
