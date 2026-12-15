from django.urls import path

from . import views

urlpatterns = [
    path("", views.scheduler_home, name="scheduler-home"),
]
