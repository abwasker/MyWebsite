"""
URL configuration for Website project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from blog import views as blog_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path("", blog_views.landing_page, name="home"),
    path("portfolio/", blog_views.portfolio_page, name="portfolio"),
    path("about/", blog_views.about_page, name="about"),
    path("speed-reader/", blog_views.speed_reader_page, name="speed-reader"),
    path("eye-speed-trainer/", blog_views.eye_speed_trainer_page, name="eye-speed-trainer"),
    path("links/", blog_views.links_page, name="links"),
    path("resume/", blog_views.resume_page, name="resume"),
    # PUBLIC. Private tools appear on it only for people who may open them (blog/tools.py).
    path("tools/", blog_views.tools_page, name="tools"),
    path("accounts/signup/", blog_views.signup_view, name="signup"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("blog/", include("blog.urls")), # http://localhost:8000/blog/posts/my
    # Staff-only listening tracker. Deliberately absent from the nav and from any
    # sitemap (Spotify Listening Tracker scope §4.3) — unlisted is not security,
    # the is_staff gate is, but there's no reason to advertise it either.
    path("listening/", include("listening.urls")),
    # Learning paths. UNLIKE listening, these reference pages are PUBLIC by design
    # (Fiber Bundles Learning Path scope §1.1) — only the study layer added in
    # Phase 4 is gated. Note this roughly quintuples the site's public page count,
    # which is why it interacts with the robots.txt / sitemap.xml backlog item.
    path("learning/", include("learning.urls")),
    # Ear-training drills (Music Interval Learning App scope). The PAGE is public
    # and interactive — the site's first of that kind — while saving progress
    # needs a login, enforced per endpoint rather than on the include. Adds public
    # pages, so it touches the same robots.txt / sitemap.xml gap as learning/.
    path("practice/", include("practice.urls")),
    # Private meeting-time converter, gated like listening/. Linked only from
    # the Tools page, which shows it to people who hold the permission.
    path("scheduler/", include("scheduler.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
