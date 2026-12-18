from django.contrib.staticfiles.views import serve
from django.urls import path, re_path
from service import views

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", views.sign_in, name="login"),
    path("logout/", views.sign_out, name="logout"),
    # Локальная раздача шрифтов, стилей и значков при DEBUG=False.
    re_path(r"^static/(?P<path>.*)$", serve, {"insecure": True}),
    path("<slug:role>/", views.panel, name="panel"),
    path("<slug:role>/select/", views.select_master, name="select"),
    path("<slug:role>/new/", views.create, name="create"),
    path("<slug:role>/order/<int:pk>/", views.detail, name="detail"),
    path("<slug:role>/order/<int:pk>/receipt/", views.receipt, name="receipt"),
    path("<slug:role>/card/", views.card, name="card"),
    path("<slug:role>/staff/", views.staff, name="staff"),
    path("<slug:role>/database/", views.database, name="database"),
    path("<slug:role>/export/<slug:fmt>/", views.export, name="export"),
]
