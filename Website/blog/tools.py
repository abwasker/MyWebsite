"""The tools on this site, and who may see each one.

Used by the public Tools page and the Portfolio, so the two cannot disagree.

🔴 A private tool lists the SAME permission its own pages check. Anyone without it
is not told the tool exists. Hiding a card is not access control: every private
tool's views still carry their own gate.

To add a tool, add an entry to ``PUBLIC_TOOLS`` or ``PRIVATE_TOOLS``.
"""

from django.urls import reverse

from learning.models import LearningPath

PUBLIC_TOOLS = [
    {
        "name": "Speed Reader",
        "description": "Read at a set pace, one word at a time, while your eyes stay still.",
        "url_name": "speed-reader",
        "link_label": "Open Speed Reader",
    },
    {
        "name": "Eye Speed Trainer",
        "description": "Follow a highlight across a still page at a set pace, to practice moving your eyes.",
        "url_name": "eye-speed-trainer",
        "link_label": "Open Eye Speed Trainer",
    },
    {
        "name": "Interval Ladder",
        "description": "Train your ear to hear the steps of a scale, in Western or Byzantine tuning.",
        "url_name": "interval-ladder",
        "link_label": "Open Interval Ladder",
    },
]

PRIVATE_TOOLS = [
    {
        "permission": "scheduler.view_dashboard",
        "name": "Meeting Times",
        "description": "One time in, everyone's local time out, with text to paste into the invite.",
        "url_name": "scheduler-home",
        "link_label": "Open Meeting Times",
    },
    {
        "permission": "listening.view_dashboard",
        "name": "Listening",
        "description": "Songs and podcast episodes collected from Spotify, with downloads.",
        "url_name": "listening-home",
        "link_label": "Open Listening",
    },
    {
        # One card per published path, because each has its own dashboard. The
        # study pages refuse unpublished paths, so those get no card.
        "permission": "learning.view_study_layer",
        "learning_paths": True,
    },
]

INVITATIONS = {
    "name": "Invitations",
    "description": "Invite family and friends to create an account, and see who has joined.",
    "url_name": "invitations",
    "link_label": "Open Invitations",
}


def _card(tool):
    return {
        "name": tool["name"],
        "description": tool["description"],
        "url": reverse(tool["url_name"]),
        "link_label": tool["link_label"],
    }


def public_tools():
    return [_card(tool) for tool in PUBLIC_TOOLS]


def private_tools_for(user):
    """The private cards this user may see, in order. Empty for visitors."""
    cards = []
    for tool in PRIVATE_TOOLS:
        if not user.has_perm(tool["permission"]):
            continue
        if tool.get("learning_paths"):
            for path in LearningPath.objects.filter(is_public=True).order_by("title"):
                cards.append({
                    "name": f"{path.title}: Study",
                    "description": "Your progress, notes and open questions on this learning path.",
                    "url": reverse("learning-dashboard", args=[path.slug]),
                    "link_label": "Open study dashboard",
                })
        else:
            cards.append(_card(tool))
    if user.is_superuser:  # the page checks the same, not a permission (accounts/views.py)
        cards.append(_card(INVITATIONS))
    return cards
