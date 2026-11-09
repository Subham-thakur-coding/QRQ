
from django.core.exceptions import ObjectDoesNotExist

from core.models import BusinessMembership


def get_active_staff_business(user):
    """Return the business of an eligible active staff employee."""

    if not user or not user.is_authenticated or not user.is_active:
        return None

    if user.role != "STAFF":
        return None

    try:
        profile = user.staff_profile
    except ObjectDoesNotExist:
        return None

    if not profile.is_active_employee or not profile.department:
        return None

    department = profile.department
    business = department.business

    if not department.is_active or not business.is_active:
        return None

    return business


def is_active_staff_for_business(user, business):
    """Check active staff eligibility for a specific business."""

    staff_business = get_active_staff_business(user)

    return (
        staff_business is not None
        and business is not None
        and staff_business.pk == business.pk
    )


def is_active_hr_for_business(user, business):
    """Check active HR membership for a specific business."""

    if not user or not user.is_authenticated or not user.is_active:
        return False

    if user.role != "HR":
        return False

    if business is None or not business.is_active:
        return False

    return BusinessMembership.objects.filter(
        user=user,
        business=business,
        role="HR",
        is_active=True,
    ).exists()


def can_access_dm(user, conversation):
    """
    Only the two currently eligible staff participants can access a DM.

    Both participants must remain active employees of the conversation's
    business. If either participant becomes ineligible, the entire DM
    becomes inaccessible to both participants.
    """

    if not user or not user.is_authenticated or not user.is_active:
        return False

    if user.role != "STAFF":
        return False

    if not is_active_staff_for_business(user, conversation.business):
        return False

    participant_ids = (
        conversation.participant_one_id,
        conversation.participant_two_id,
    )

    if user.pk not in participant_ids:
        return False

    participants = (
        conversation.participant_one,
        conversation.participant_two,
    )

    return all(
        is_active_staff_for_business(participant, conversation.business)
        for participant in participants
    )


def can_monitor_dm(user, conversation):
    """HR has read-only monitoring access within its own business."""

    return is_active_hr_for_business(user, conversation.business)


def can_access_group(user, conversation):
    """Only active HR creators and active staff members can access a group."""

    if not user or not user.is_authenticated or not user.is_active:
        return False

    if not conversation.is_active:
        return False

    if user.role == "HR":
        if not is_active_hr_for_business(user, conversation.business):
            return False

        if conversation.created_by_id != user.pk:
            return False

    elif user.role == "STAFF":
        if not is_active_staff_for_business(user, conversation.business):
            return False

    else:
        return False

    return conversation.memberships.filter(
        user=user,
        is_active=True,
    ).exists()


def can_manage_group(user, conversation):
    """Only the active HR creator can manage an active group."""

    if not conversation.is_active:
        return False

    return (
        is_active_hr_for_business(user, conversation.business)
        and conversation.created_by_id == user.pk
        and conversation.memberships.filter(
            user=user,
            is_active=True,
        ).exists()
    )
