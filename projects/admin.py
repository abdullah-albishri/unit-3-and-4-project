from django.contrib import admin

from .models import Project, Task, TaskComment


class TaskInline(admin.TabularInline):
    model = Task
    fields = ["title", "assignee", "status", "priority", "due_date"]
    extra = 0


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "company", "department", "owner", "status", "due_date"]
    list_filter = ["status", "company"]
    search_fields = ["name", "company__name"]
    inlines = [TaskInline]


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "project", "assignee", "status", "priority", "due_date"]
    list_filter = ["status", "priority"]
    search_fields = ["title", "project__name"]


admin.site.register(TaskComment)
