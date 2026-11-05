from django.contrib import admin
from .models import Department, Service

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "business", "is_active")
    list_filter = ("business", "is_active")
    search_fields = ("name", "code")

@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "department", "fee", "estimated_duration", "is_active")
    list_filter = ("department", "is_active")
    search_fields = ("name",)