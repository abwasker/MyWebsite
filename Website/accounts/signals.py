"""Keep each user's Profile, and its unique email, in step with the user."""

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

from .models import Profile, normalize_email


def email_taken(email, user=None):
    """Whether another account already uses this address."""
    email = normalize_email(email)
    return bool(email) and Profile.objects.filter(email=email).exclude(user_id=user.pk if user else None).exists()


def _skip(raw, update_fields):
    # raw: loaddata, which loads profiles itself. update_fields: each login saves last_login.
    return raw or (update_fields is not None and "email" not in update_fields)


@receiver(pre_save, sender=get_user_model())
def refuse_duplicate_email(instance, raw, update_fields, **kwargs):
    """Forms check first and explain. This stops everything else BEFORE the user is saved."""
    if not _skip(raw, update_fields) and email_taken(instance.email, instance):
        raise ValidationError({"email": "Another account already uses this email address."})


@receiver(post_save, sender=get_user_model())
def sync_profile(instance, raw, update_fields, **kwargs):
    if not _skip(raw, update_fields):
        Profile.objects.update_or_create(user=instance, defaults={"email": normalize_email(instance.email)})


@receiver(pre_delete, sender=get_user_model())
def forget_in_admin_history(sender, instance, **kwargs):
    """Admin history copies the name of whatever was edited. Keep the entry, not the name."""
    entries = LogEntry.objects.filter(
        Q(content_type=ContentType.objects.get_for_model(sender), object_id=str(instance.pk))
        | Q(content_type__app_label="blog", content_type__model="comment",
            object_id__in=[str(pk) for pk in instance.comments.values_list("pk", flat=True)])
    )
    entries.update(object_repr="Former member", change_message="")
