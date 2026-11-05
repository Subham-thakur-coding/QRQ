
from django.contrib import admin

from .models import Business, BusinessMembership


class BusinessMembershipInline(admin.TabularInline):
    model = BusinessMembership
    extra = 1
    fields = ("user", "role", "is_active", "created_at")
    readonly_fields = ("created_at",)


@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ("name", "business_type", "phone", "is_active")
    list_filter = ("business_type", "is_active")
    search_fields = ("name", "phone", "email")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [BusinessMembershipInline]


@admin.register(BusinessMembership)
class BusinessMembershipAdmin(admin.ModelAdmin):
    list_display = (
        "business",
        "user",
        "role",
        "is_active",
        "created_at",
    )

    list_filter = ("role", "is_active", "business")
    search_fields = (
        "business__name",
        "user__username",
        "user__email",
    )

    readonly_fields = ("created_at",)

    autocomplete_fields = ("business", "user")
