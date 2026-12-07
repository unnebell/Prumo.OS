from django.urls import path
from . import views

app_name = 'proposals'

urlpatterns = [
    path('', views.proposal_list, name='list'),
    path('nova/', views.proposal_create, name='create'),
    path('logs/', views.proposal_logs, name='logs'),
    path('importar-planilha/', views.proposal_import_spreadsheet, name='import_spreadsheet'),
    path('<int:pk>/editar/', views.proposal_edit, name='edit'),
    path('<int:pk>/preview/', views.proposal_preview, name='preview'),
    path('<int:pk>/pdf/', views.proposal_pdf, name='pdf'),
    path('<int:pk>/docx/', views.proposal_docx, name='docx'),
    path('<int:pk>/duplicar/', views.proposal_duplicate, name='duplicate'),
    path('<int:pk>/excluir/', views.proposal_delete, name='delete'),
]
