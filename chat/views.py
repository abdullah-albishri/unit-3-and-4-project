from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q, Count, Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateformat import time_format
from django.views.decorators.http import require_GET, require_POST

from accounts.attachments import first_error, save_attachments, serve_attachment
from accounts.decorators import employee_required
from accounts.utils import company_of
from workflow.ai import suggest_reply, summarize
from .forms import MessageForm, NewConversationForm
from .models import Conversation, Message, MessageFile, mark_read, with_unread


def my_conversations(request):
    return Conversation.objects.filter(company=company_of(request), participants=request.user)


def get_conversation(request, pk):
    return get_object_or_404(my_conversations(request), pk=pk)


def message_json(message, user):
    sender = message.sender.get_full_name() or message.sender.email or message.sender.get_username()
    return {"id": message.pk, "sender": sender, "text": message.text,
            "files": [{"name": f.name, "url": f.url, "image": f.is_image, "size": f.size_label} for f in message.files.all()],
            "mine": message.sender_id == user.pk, "time": time_format(timezone.localtime(message.created_at), "H:i")}


@employee_required
def chat_page(request, pk=None):
    conversations = my_conversations(request).prefetch_related(
        Prefetch("participants", queryset=get_user_model().objects.select_related("employee"))
    )
    query = request.GET.get("q", "").strip()
    if query:
        conversations = conversations.filter(Q(name__icontains=query) | Q(participants__first_name__icontains=query) |
                                              Q(participants__last_name__icontains=query) | Q(participants__email__icontains=query)).distinct()
    active = get_conversation(request, pk) if pk is not None else None
    if active:
        # Opening a conversation clears its unread badge
        mark_read(active, request.user)
    conversations = with_unread(conversations, request.user)
    items = [(conversation, conversation.title_for(request.user), conversation.last_message()) for conversation in conversations]
    context = {"items": items, "active": active, "query": query, "message_form": MessageForm()}
    if active:
        context.update({"active_title": active.title_for(request.user),
                        "messages_list": active.messages.select_related("sender").prefetch_related("files").order_by("created_at", "pk"),
                        "last_id": active.messages.order_by("-pk").values_list("pk", flat=True).first() or 0})
    return render(request, "chat/chat.html", context)


@employee_required
def new_conversation(request):
    initial = {}
    department_id = request.GET.get("department", "")
    if department_id.isdigit():
        # "Group chat for this department" from the department page: everyone in it, ticked
        department = company_of(request).departments.filter(pk=department_id).first()
        if department:
            initial = {
                "name": f"قسم {department.name}",
                "participants": get_user_model().objects.filter(employee__department=department).exclude(pk=request.user.pk),
            }
    form = NewConversationForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        people = list(form.cleaned_data["participants"])
        if len(people) == 1:
            for conversation in my_conversations(request).filter(is_group=False).prefetch_related("participants"):
                participants = list(conversation.participants.all())
                if len(participants) == 2 and {person.pk for person in participants} == {request.user.pk, people[0].pk}:
                    return redirect("chat:detail", pk=conversation.pk)
        with transaction.atomic():
            conversation = Conversation.objects.create(company=company_of(request), is_group=len(people) > 1,
                                                       name=form.cleaned_data["name"].strip() if len(people) > 1 else "")
            conversation.participants.add(request.user, *people)
        return redirect("chat:detail", pk=conversation.pk)
    return render(request, "chat/new.html", {"form": form, "company": company_of(request)})


@employee_required
@require_POST
def send_message(request, pk):
    conversation = get_conversation(request, pk)
    form = MessageForm(request.POST, request.FILES)
    if not form.is_valid():
        error = first_error(form)
        if request.headers.get("X-Requested-With") == "fetch":
            return JsonResponse({"error": error}, status=400)
        messages.error(request, error)
        return redirect("chat:detail", pk=pk)
    # Together, so nobody receives the message before its files are ready
    with transaction.atomic():
        message = Message.objects.create(conversation=conversation, sender=request.user, text=form.cleaned_data["text"])
        save_attachments(MessageFile, form.cleaned_data["files"], message=message)
    Conversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    mark_read(conversation, request.user)
    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse({"message": message_json(message, request.user)})
    return redirect("chat:detail", pk=pk)


@employee_required
@require_GET
def message_file(request, pk, file_pk):
    """Only people in the conversation can open its files."""
    conversation = get_conversation(request, pk)
    return serve_attachment(get_object_or_404(MessageFile, pk=file_pk, message__conversation=conversation))


@employee_required
@require_GET
def poll_messages(request, pk):
    conversation = get_conversation(request, pk)
    try:
        after = max(0, int(request.GET.get("after", "0")))
    except (TypeError, ValueError):
        after = 0
    messages_qs = list(conversation.messages.filter(pk__gt=after).select_related("sender").prefetch_related("files").order_by("pk")[:100])
    if messages_qs:
        mark_read(conversation, request.user)
    return JsonResponse({"messages": [message_json(item, request.user) for item in messages_qs]})


@employee_required
@require_POST
def summarize_chat(request, pk):
    conversation = get_conversation(request, pk)
    visible_messages = conversation.messages.select_related("sender").order_by("created_at", "pk")
    lines = [f"{item.sender.get_full_name() or item.sender.email}: {item.preview}" for item in visible_messages]
    return JsonResponse(summarize(lines, request.user))


@employee_required
@require_POST
def suggest_chat_reply(request, pk):
    conversation = get_conversation(request, pk)
    visible_messages = conversation.messages.select_related("sender").order_by("created_at", "pk")
    lines = [f"{item.sender.get_full_name() or item.sender.email}: {item.preview}" for item in visible_messages]
    return JsonResponse(suggest_reply(lines, request.user))


@employee_required
@require_POST
def start_direct(request):
    """The "مراسلة" button on a profile: open the 1-to-1 chat, creating it the first time."""
    other = get_object_or_404(
        get_user_model(), pk=request.POST.get("user_id") or 0, employee__company=company_of(request), is_active=True
    )
    if other.pk == request.user.pk:
        return redirect("chat:list")
    for conversation in my_conversations(request).filter(is_group=False).prefetch_related("participants"):
        if {person.pk for person in conversation.participants.all()} == {request.user.pk, other.pk}:
            return redirect("chat:detail", pk=conversation.pk)
    with transaction.atomic():
        conversation = Conversation.objects.create(company=company_of(request))
        conversation.participants.add(request.user, other)
    return redirect("chat:detail", pk=conversation.pk)


@employee_required
@require_POST
def leave_group(request, pk):
    conversation = get_conversation(request, pk)
    if not conversation.is_group:
        messages.error(request, "ما تقدر تطلع من محادثة خاصة.")
        return redirect("chat:detail", pk=pk)
    conversation.participants.remove(request.user)
    messages.success(request, f"طلعت من «{conversation.name}».")
    return redirect("chat:list")
