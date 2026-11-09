
from django.contrib import admin


class StaffChatAdminRestricted(admin.ModelAdmin):
    """
    Staff Chat data must only be accessed through the
    role-authorized Staff Chat application.

    Do not expose chat data through Django Admin.
    """

    def has_module_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
