from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("predict", views.predict, name="predict"),
    path("api/model-info", views.model_info, name="model_info"),
    path("outputs/<path:filename>", views.serve_output, name="serve_output"),
]
