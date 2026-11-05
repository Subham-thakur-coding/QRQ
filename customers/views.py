
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render

from accounts.decorators import role_required
from .forms import CustomerProfileForm
from .models import CustomerProfile


@login_required
@role_required("CUSTOMER")
def customer_profile(request):
    profile, created = CustomerProfile.objects.get_or_create(
        user=request.user,
    )

    if request.method == "POST":
        form = CustomerProfileForm(
            request.POST,
            user=request.user,
            profile=profile,
        )

        if form.is_valid():
            with transaction.atomic():
                form.save()

            messages.success(
                request,
                "Your profile has been updated successfully.",
            )
            return redirect("customers:profile")

    else:
        form = CustomerProfileForm(
            user=request.user,
            profile=profile,
        )

    return render(
        request,
        "customers/profile.html",
        {
            "form": form,
            "profile": profile,
        },
    )
