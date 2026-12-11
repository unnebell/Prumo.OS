from django.urls import path
from . import views

app_name = 'core'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('entrar/', views.login_view, name='login'),
    path('sair/', views.logout_view, name='logout'),
    path('usuarios/', views.users_view, name='users'),
    path('usuarios/<int:pk>/editar/', views.user_edit, name='user_edit'),
    path('usuarios/<int:pk>/excluir/', views.user_delete, name='user_delete'),
    path('configuracoes/', views.settings_view, name='settings'),
    path('tema/', views.switch_theme, name='switch_theme'),
    path('tema/resetar-personalizado/', views.reset_custom_theme, name='reset_custom_theme'),
]
