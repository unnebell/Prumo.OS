from django.urls import path
from . import views

app_name = 'builders'

urlpatterns = [
    path('', views.builder_list, name='list'),
    path('nova/', views.builder_create, name='create'),
    path('<int:pk>/', views.builder_detail, name='detail'),
    path('<int:pk>/editar/', views.builder_edit, name='edit'),
    path('<int:pk>/excluir/', views.builder_delete, name='delete'),
    path('<int:builder_pk>/empreendimentos/novo/', views.enterprise_create, name='enterprise_create'),
    path('empreendimentos/<int:pk>/editar/', views.enterprise_edit, name='enterprise_edit'),
    path('empreendimentos/<int:pk>/excluir/', views.enterprise_delete, name='enterprise_delete'),
]
