from django.urls import path
from . import views

urlpatterns = [
    # Home
    path('', views.home, name='home'),
    
    # User Auth
    path('user/register/', views.user_register, name='user_register'),
    path('user/login/', views.user_login, name='user_login'),
    path('user/logout/', views.user_logout, name='user_logout'),
    
    # Vendor Auth
    path('vendor/register/', views.vendor_register, name='vendor_register'),
    path('vendor/login/', views.vendor_login, name='vendor_login'),
    
    # User Dashboard & Booking
    path('user/dashboard/', views.user_dashboard, name='user_dashboard'),
    path('search/', views.search_buses, name='search_buses'),
    path('select-seats/<int:schedule_id>/', views.select_seats, name='select_seats'),
    path('passenger-details/', views.passenger_details, name='passenger_details'),
    path('payment/', views.payment, name='payment'),
    path('my-bookings/', views.my_bookings, name='my_bookings'),
    path('booking-status/<int:booking_id>/', views.booking_status, name='booking_status'),
    path('retry-payment/<int:booking_id>/', views.retry_payment, name='retry_payment'),
    
    # Vendor Dashboard
    path('vendor/dashboard/', views.vendor_dashboard, name='vendor_dashboard'),
    path('vendor/add-bus/', views.add_bus, name='add_bus'),
    path('vendor/edit-bus/<int:bus_id>/', views.edit_bus, name='edit_bus'),
    path('vendor/delete-bus/<int:bus_id>/', views.delete_bus, name='delete_bus'),
    path('vendor/add-route/', views.add_route, name='add_route'),
    path('vendor/manage-routes/', views.manage_routes, name='manage_routes'),
    path('vendor/delete-route/<int:route_id>/', views.delete_route, name='delete_route'),
    path('vendor/add-schedule/', views.add_schedule, name='add_schedule'),
    path('vendor/edit-schedule/<int:schedule_id>/', views.edit_schedule, name='edit_schedule'),
    path('vendor/delete-schedule/<int:schedule_id>/', views.delete_schedule, name='delete_schedule'),
    path('vendor/coupons/', views.manage_coupons, name='manage_coupons'),
    path('vendor/add-coupon/', views.add_coupon, name='add_coupon'),
    path('vendor/edit-coupon/<int:coupon_id>/', views.edit_coupon, name='edit_coupon'),
    path('vendor/delete-coupon/<int:coupon_id>/', views.delete_coupon, name='delete_coupon'),
    path('vendor/view-bookings/', views.view_bookings, name='view_bookings'),
    path('vendor/view-bookings/<int:bus_id>/', views.view_bookings, name='view_bookings_bus'),
    path('vendor/view-schedule-bookings/<int:schedule_id>/', views.view_schedule_bookings, name='view_schedule_bookings'),
    
    # API Endpoints
    path('api/validate-coupon/', views.validate_coupon_api, name='validate_coupon_api'),
    path('api/create-order/', views.create_order_api, name='create_order_api'),
    path('api/verify-payment/', views.verify_payment_api, name='verify_payment_api'),
    path('api/verify-upi-payment/', views.verify_upi_payment_api, name='verify_upi_payment_api'),
]