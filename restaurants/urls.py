from django.urls import path

from . import views

app_name = "restaurants"

urlpatterns = [
    path("", views.restaurant_list, name="list"),
    path("manage/profile/", views.restaurant_profile, name="profile"),
    path("<slug:slug>/", views.restaurant_detail, name="detail"),
    path("<slug:slug>/review/", views.add_review, name="add_review"),
]
