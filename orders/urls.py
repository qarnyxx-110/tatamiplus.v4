from django.urls import path

from . import views
from . import manual_transfer_views

app_name = 'orders'

urlpatterns = [
	path('checkout/address/', views.address_step, name='address'),
	path('checkout/review/', views.review, name='review'),
	path('checkout/pay/', views.pay, name='pay'),
	path('checkout/manual-transfer/', manual_transfer_views.start_manual_transfer_view, name='manual_transfer_start'),
	path('payment/callback/', views.payment_callback, name='callback'),
	path('payment/mock/<str:authority>/', views.mock_gateway, name='mock_gateway'),
	path('orders/', views.order_list, name='list'),
	path('orders/<str:number>/manual-transfer/', manual_transfer_views.manual_transfer_detail, name='manual_transfer'),
	path('orders/<str:number>/manual-transfer/cancel/', manual_transfer_views.cancel_manual_transfer_view, name='manual_transfer_cancel'),
	path('orders/<str:number>/', views.order_detail, name='detail'),
]
