from django.urls import path
from . import views

app_name = 'proposals'

urlpatterns = [
    path('', views.proposal_list, name='list'),
    path('nova/', views.proposal_create, name='create'),
    path('logs/', views.proposal_logs, name='logs'),
    path('logs/limpar/', views.proposal_logs_clear, name='logs_clear'),
    path('importar-planilha/', views.proposal_import_spreadsheet, name='import_spreadsheet'),
    path('<int:pk>/editar/', views.proposal_edit, name='edit'),
    path('<int:pk>/tabelas/', views.proposal_tables_edit, name='tables_edit'),
    path('<int:pk>/pagamento/', views.proposal_payment_edit, name='payment_edit'),
    path('<int:pk>/aprovar/', views.proposal_approve, name='approve'),
    path('<int:pk>/ordem-servico/', views.service_order_preview, name='service_order_preview'),
    path('<int:pk>/ordem-servico/observacoes/', views.service_order_update_observations, name='service_order_observations'),
    path('<int:pk>/ordem-servico/pdf/', views.service_order_pdf, name='service_order_pdf'),
    path('<int:pk>/ordem-servico/docx/', views.service_order_docx, name='service_order_docx'),
    path('<int:pk>/preview/', views.proposal_preview, name='preview'),
    path('<int:pk>/pdf/', views.proposal_pdf, name='pdf'),
    path('<int:pk>/docx/', views.proposal_docx, name='docx'),
    path('<int:pk>/duplicar/', views.proposal_duplicate, name='duplicate'),
    path('<int:pk>/excluir/', views.proposal_delete, name='delete'),
]
