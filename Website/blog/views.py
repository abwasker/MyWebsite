from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.core.cache import cache
from django.urls import reverse

from learning.models import LearningPath

from .forms import CommentForm
from .models import BlogPost, Comment, Poem
from .tools import private_tools_for, public_tools

portfolio_content = {
    "name": "Anosh",
    "headline": "Developer | Creative Thinker | Problem Solver",
    "summary": "I build clean, practical web experiences with a focus on useful design and maintainable code.",
    "skills": [
        "Python",
        "Django",
        "HTML/CSS",
        "JavaScript",
        "Git & GitHub",
        "SQL",
    ],
    "experience": [
        {
            "role": "Freelance Developer",
            "company": "Independent",
            "period": "2024 - Present",
            "details": "Built personal and client web projects with Django, focusing on clear UX and stable deployment workflows.",
        }
    ],
    # Shown on BOTH the portfolio page and the (password-protected) resume, so
    # keep entries useful in either context.
    #
    # `url` is optional: a project with no url renders as a description only.
    # That exists for work that has nowhere public to send someone.
    "projects": [
        {
            "name": "A Notion To Ponder",
            "description": "This site: a Django blog and portfolio platform with posts, poetry, "
                           "comment moderation, and a hardened production deployment behind "
                           "nginx and gunicorn.",
            "url": "/",
            "link_label": "View Website",
        },
        {
            "name": "Speed Reader",
            "description": "A browser tool for reading at a set pace, one chunk at a time, "
                           "without the eye having to travel back across the line.",
            "url": "/speed-reader/",
            "link_label": "Open Speed Reader",
        },
        {
            "name": "Eye Speed Trainer",
            "description": "The Speed Reader's opposite: the page stays still and a highlight "
                           "jumps across it at a set pace for your eyes to follow.",
            "url": "/eye-speed-trainer/",
            "link_label": "Open Eye Speed Trainer",
        },
        {
            "name": "Interval Ladder",
            "description": "An ear-training tool for hearing the steps of a scale, named three "
                           "ways: solfège, numbers, and Byzantine neumes, with a choice of "
                           "Western or Byzantine tuning.",
            # The page's only entry point — PR #17 shipped the app without one.
            "url": "/practice/interval-ladder/",
            "link_label": "Open Interval Ladder",
        },
        {
            "name": "Spotify Listening Tracker",
            "description": "A Django app that builds the listening history Spotify's API will "
                           "not give you: it polls for what is playing, accumulates songs and "
                           "podcast episodes into its own tables, and groups repeated "
                           "observations into real listening sessions. The data is private, so "
                           "the page itself is not public.",
            # Deliberately NOT linked to /listening/ — that page is staff-only, so a
            # public link would only bounce visitors to a login form, and the scope
            # (§4.3) says keep the route unadvertised.
            "url": "https://github.com/abwasker/MyWebsite",
            "link_label": "View Source",
        },
        {
            "name": "Resume Access",
            "description": "Password-protected resume view for employers and potential clients.",
            "url": "/resume/",
            "link_label": "Open Resume",
        },
    ],
    "education": "Add your degree, certifications, or formal training details here.",
}


def landing_page(request):
    latest_posts = BlogPost.objects.published().select_related("category")[:3]
    return render(
        request,
        "home.html",
        {
            "latest_posts": latest_posts,
        },
    )


def portfolio_page(request):
    """The projects page, plus a card for any PUBLISHED learning path.

    Driven by the database rather than hardcoded, so the card reflects what is
    actually published and gains a second path without a code change. The
    template hides the card entirely when nothing is public — which matters,
    because `is_public` defaults to False and production has no learning content
    until the path is imported and published there.
    """
    learning_paths = (
        LearningPath.objects.filter(is_public=True)
        .annotate(
            module_count=Count(
                "notes",
                filter=Q(notes__kind="module", notes__is_archived=False),
                distinct=True,
            ),
            concept_count=Count(
                "notes",
                filter=Q(notes__kind="concept", notes__is_archived=False),
                distinct=True,
            ),
        )
        .order_by("title")
    )
    return render(request, "portfolio.html", {
        "portfolio": portfolio_content,
        "learning_paths": learning_paths,
        "private_tools": private_tools_for(request.user),
    })


def tools_page(request):
    """Every tool this person may open. Public; private tools are left out of the
    context entirely for anyone without access, not just hidden in the template."""
    return render(request, "tools.html", {
        "public_tools": public_tools(),
        "private_tools": private_tools_for(request.user),
    })


def about_page(request):
    return render(request, "about.html")


def speed_reader_page(request):
    return render(request, "speedreader.html")


def eye_speed_trainer_page(request):
    return render(request, "eyespeedtrainer.html")


def links_page(request):
    return render(request, "links.html")


def resume_page(request):
    session_key = "resume_access_granted"
    access_password = getattr(settings, "RESUME_ACCESS_PASSWORD", "viewresumeonwebsite")
    request_email = getattr(settings, "RESUME_REQUEST_EMAIL", "testemail@test.com")

    if request.method == "POST":
        if request.POST.get("action") == "lock":
            request.session.pop(session_key, None)
            messages.success(request, "Resume has been locked.")
            return redirect("resume")

        submitted_password = request.POST.get("resume_password", "")
        if submitted_password == access_password:
            request.session[session_key] = True
            messages.success(request, "Resume access granted.")
            return redirect("resume")
        messages.error(request, "Incorrect password. Please try again.")

    has_access = request.session.get(session_key, False)
    return render(
        request,
        "resume.html",
        {
            "has_access": has_access,
            "portfolio": portfolio_content,
            "request_email": request_email,
        },
    )


def blog_home(request):
    posts = (
        BlogPost.objects.published()
        .select_related("category")
        .prefetch_related("tags")
    )
    return render(
        request,
        "blog/all-posts.html",
        {
            "all_posts": posts,
        },
    )


def poetry_home(request):
    return render(
        request,
        "blog/poetry.html",
        {
            "poems": Poem.objects.all(),
        },
    )


def poem_detail(request, slug):
    identified_poem = get_object_or_404(Poem, slug=slug)
    related_musing = None
    if identified_poem.related_musing_post_id:
        related_musing = (
            BlogPost.objects.published()
            .filter(pk=identified_poem.related_musing_post_id)
            .first()
        )
    return render(
        request,
        "blog/poem-detail.html",
        {
            "poem": identified_poem,
            "related_musing": related_musing,
        },
    )


def post_details(request, slug):
    identified_post = get_object_or_404(
        BlogPost.objects.published().select_related("category").prefetch_related("tags"),
        slug=slug,
    )

    approved_comments = (
        identified_post.comments.filter(is_approved=True)
        .select_related("user")
    )

    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), login_url=reverse("login"))

        if not identified_post.allow_comments:
            messages.error(request, "Comments are closed for this post.")
            return redirect("post-details", slug=slug)

        comment_form = CommentForm(request.POST)
        if comment_form.is_valid():
            if comment_form.cleaned_data.get("website"):
                messages.error(request, "Comment could not be posted.")
                return redirect("post-details", slug=slug)

            rate_limit_message = _check_comment_rate_limit(request.user.id)
            if rate_limit_message:
                comment_form.add_error(None, rate_limit_message)
            else:
                Comment.objects.create(
                    post=identified_post,
                    post_slug=slug,
                    post_title=identified_post.title,
                    user=request.user,
                    content=comment_form.cleaned_data["content"],
                )
                messages.success(
                    request,
                    "Comment submitted. It will appear once approved by an admin.",
                )
                return redirect("post-details", slug=slug)
    else:
        comment_form = CommentForm() if identified_post.allow_comments else None

    return render(
        request,
        "blog/post-detail.html",
        {
            "post": identified_post,
            "approved_comments": approved_comments,
            "comment_form": comment_form,
        },
    )


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("home")

    if request.method == "POST":
        messages.info(
            request,
            "Public signup is closed for v1. Accounts are created by the site admin.",
        )
        return redirect("signup")

    return render(request, "registration/signup.html")


def _check_comment_rate_limit(user_id):
    now = timezone.now()
    minute_key = f"comment-cooldown-{user_id}"
    daily_key = f"comment-daily-{user_id}-{now.date().isoformat()}"

    if cache.get(minute_key):
        return "Please wait a few seconds before posting another comment."

    day_count = cache.get(daily_key, 0)
    if day_count >= 20:
        return "You have reached the daily comment limit. Try again tomorrow."

    cache.set(minute_key, 1, timeout=20)
    cache.set(daily_key, day_count + 1, timeout=86400)
    return None
