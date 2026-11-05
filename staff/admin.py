# staff/admin.py
from django.contrib import admin
from .models import StaffProfile

@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = ("employee_id", "user", "department", "designation", "is_active_employee")
    list_filter = ("department", "is_active_employee")
    search_fields = ("employee_id", "user__username")