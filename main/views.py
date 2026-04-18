from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.models import User
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Sum
from datetime import datetime, date, timedelta
from django.http import JsonResponse
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
import json
import razorpay

from .models import UserProfile, Route, RouteStop, Bus, RouteSchedule, Seat, Booking, Coupon, BookingPassenger

razorpay_client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))

# ========== AUTHENTICATION ==========

def home(request):
    return render(request, 'main/home.html')

def user_register(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        password = request.POST.get('password')
        confirm = request.POST.get('confirm_password')
        
        if password != confirm:
            messages.error(request, "Passwords don't match")
            return redirect('user_register')
        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect('user_register')
        
        user = User.objects.create_user(username=username, email=email, password=password)
        profile = user.profile
        profile.user_type = 'user'
        profile.phone = phone
        profile.save()
        
        login(request, user)
        messages.success(request, "Registration successful!")
        return redirect('user_dashboard')
    
    return render(request, 'main/user_register.html')

def vendor_register(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        password = request.POST.get('password')
        confirm = request.POST.get('confirm_password')
        
        if password != confirm:
            messages.error(request, "Passwords don't match")
            return redirect('vendor_register')
        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists")
            return redirect('vendor_register')
        
        user = User.objects.create_user(username=username, email=email, password=password)
        profile = user.profile
        profile.user_type = 'vendor'
        profile.phone = phone
        profile.save()
        
        login(request, user)
        messages.success(request, "Vendor registration successful!")
        return redirect('vendor_dashboard')
    
    return render(request, 'main/vendor_register.html')

def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        
        if user and hasattr(user, 'profile') and user.profile.user_type == 'user':
            login(request, user)
            return redirect('user_dashboard')
        messages.error(request, "Invalid credentials")
    
    return render(request, 'main/user_login.html')

def vendor_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        
        if user and hasattr(user, 'profile') and user.profile.user_type == 'vendor':
            login(request, user)
            return redirect('vendor_dashboard')
        messages.error(request, "Invalid credentials")
    
    return render(request, 'main/vendor_login.html')

def user_logout(request):
    logout(request)
    return redirect('home')

# ========== USER VIEWS ==========

@login_required(login_url='user_login')
def user_dashboard(request):
    return render(request, 'main/user_dashboard.html')

@login_required(login_url='user_login')
def search_buses(request):
    if request.method == 'GET' and request.GET.get('origin'):
        origin = request.GET.get('origin').strip()
        destination = request.GET.get('destination').strip()
        travel_date = request.GET.get('travel_date')
        
        if origin == destination:
            messages.error(request, "Origin and destination cannot be same")
            return redirect('search_buses')
        
        schedules = RouteSchedule.objects.filter(travel_date=travel_date, bus__is_active=True)
        results = []
        
        for schedule in schedules:
            route = schedule.route
            all_stops = [route.origin] + list(route.stops.values_list('stop_name', flat=True)) + [route.destination]
            
            if origin in all_stops and destination in all_stops:
                origin_idx = all_stops.index(origin)
                dest_idx = all_stops.index(destination)
                
                if origin_idx < dest_idx:
                    from_dist = 0
                    to_dist = route.total_distance
                    
                    for stop in route.stops.all():
                        if stop.stop_name == origin:
                            from_dist = stop.distance_from_origin
                        if stop.stop_name == destination:
                            to_dist = stop.distance_from_origin
                    
                    distance = abs(to_dist - from_dist)
                    sitting_price = distance * float(schedule.bus.sitting_price_per_km)
                    sleeper_price = distance * float(schedule.bus.sleeper_price_per_km)
                    
                    results.append({
                        'schedule': schedule,
                        'distance': round(distance, 2),
                        'sitting_price': round(sitting_price, 2),
                        'sleeper_price': round(sleeper_price, 2),
                        'origin': origin,
                        'destination': destination,
                    })
        
        return render(request, 'main/search_results.html', {
            'schedules': results,
            'travel_date': travel_date,
            'origin': origin,
            'destination': destination
        })
    
    all_stops = set()
    for route in Route.objects.all():
        all_stops.add(route.origin)
        all_stops.add(route.destination)
        for stop in route.stops.all():
            all_stops.add(stop.stop_name)
    
    return render(request, 'main/search_buses.html', {'stops': sorted(all_stops)})

@login_required(login_url='user_login')
def select_seats(request, schedule_id):
    schedule = get_object_or_404(RouteSchedule, id=schedule_id)
    origin = request.GET.get('origin')
    destination = request.GET.get('destination')
    
    # Clear expired holds
    Seat.objects.filter(status='hold', hold_expiry__lt=timezone.now()).update(status='available', hold_expiry=None)
    
    # Get all seats - mark booked ones
    sitting_seats = schedule.seats.filter(seat_type='sitting')
    sleeper_seats = schedule.seats.filter(seat_type='sleeper')
    
    # Calculate distance and price
    from_dist = 0
    to_dist = schedule.route.total_distance
    
    for stop in schedule.route.stops.all():
        if stop.stop_name == origin:
            from_dist = stop.distance_from_origin
        if stop.stop_name == destination:
            to_dist = stop.distance_from_origin
    
    distance = abs(to_dist - from_dist)
    sitting_price = distance * float(schedule.bus.sitting_price_per_km)
    sleeper_price = distance * float(schedule.bus.sleeper_price_per_km)
    
    request.session['booking_session'] = {
        'schedule_id': schedule.id,
        'origin': origin,
        'destination': destination,
        'distance': distance,
        'sitting_price': float(sitting_price),
        'sleeper_price': float(sleeper_price)
    }
    
    return render(request, 'main/select_seats.html', {
        'schedule': schedule,
        'sitting_seats': sitting_seats,
        'sleeper_seats': sleeper_seats,
        'origin': origin,
        'destination': destination,
        'distance': round(distance, 2),
        'sitting_price': round(sitting_price, 2),
        'sleeper_price': round(sleeper_price, 2),
    })
@login_required(login_url='user_login')
def passenger_details(request):
    if request.method == 'POST':
        selected_seats = request.POST.get('selected_seats', '')
        if not selected_seats:
            messages.error(request, "Please select seats first")
            return redirect('search_buses')
        
        selected_seats_list = [s.strip() for s in selected_seats.split(',') if s.strip()]
        schedule_id = request.POST.get('schedule_id')
        
        if not schedule_id:
            messages.error(request, "Schedule not found")
            return redirect('search_buses')
        
        schedule = get_object_or_404(RouteSchedule, id=schedule_id)
        origin = request.POST.get('origin')
        destination = request.POST.get('destination')
        distance = request.POST.get('distance')
        
        # Get prices from POST
        sitting_price = float(request.POST.get('sitting_price', 0))
        sleeper_price = float(request.POST.get('sleeper_price', 0))
        
        # Calculate individual seat prices based on seat type
        seat_prices = []
        for seat_num in selected_seats_list:
            try:
                seat = schedule.seats.get(seat_number=seat_num)
                if seat.seat_type == 'sitting':
                    seat_prices.append(sitting_price)
                else:
                    seat_prices.append(sleeper_price)
            except Seat.DoesNotExist:
                seat_prices.append(sitting_price)
        
        subtotal = sum(seat_prices)
        
        # Hold seats for 1 hour
        hold_expiry = timezone.now() + timedelta(hours=1)
        for seat_num in selected_seats_list:
            try:
                seat = schedule.seats.get(seat_number=seat_num)
                if seat.status == 'available':
                    seat.status = 'hold'
                    seat.hold_expiry = hold_expiry
                    seat.save()
            except Seat.DoesNotExist:
                pass
        
        request.session['held_seats'] = selected_seats_list
        request.session['hold_expiry'] = hold_expiry.isoformat()
        
        return render(request, 'main/passenger_details.html', {
            'selected_seats': selected_seats_list,
            'schedule': schedule,
            'origin': origin,
            'destination': destination,
            'distance': distance,
            'sitting_price': sitting_price,
            'sleeper_price': sleeper_price,
            'seat_prices': seat_prices,
            'subtotal': subtotal
        })
    
    return redirect('search_buses')

@login_required(login_url='user_login')
def payment(request):
    if request.method == 'POST':
        selected_seats = request.POST.get('selected_seats', '').split(',')
        if not selected_seats or selected_seats[0] == '':
            messages.error(request, "Please select seats first")
            return redirect('search_buses')
        
        booking_session = request.session.get('booking_session', {})
        schedule = get_object_or_404(RouteSchedule, id=request.POST.get('schedule_id'))
        
        # Collect passenger details
        passengers = []
        seat_prices = []
        
        for seat_num in selected_seats:
            try:
                seat = schedule.seats.get(seat_number=seat_num)
                if seat.seat_type == 'sitting':
                    price = float(request.POST.get('sitting_price', 0))
                else:
                    price = float(request.POST.get('sleeper_price', 0))
                seat_prices.append(price)
                
                passengers.append({
                    'seat_number': seat_num,
                    'name': request.POST.get(f'name_{seat_num}', ''),
                    'age': request.POST.get(f'age_{seat_num}', 0),
                    'gender': request.POST.get(f'gender_{seat_num}', ''),
                })
            except Seat.DoesNotExist:
                pass
        
        subtotal = sum(seat_prices)
        
        # Get coupon discount from form
        coupon_code = request.POST.get('coupon_code', '')
        discount_amount = float(request.POST.get('discount_amount', 0))
        final_amount = float(request.POST.get('final_amount', subtotal - discount_amount))
        
        # If no discount from form, calculate based on coupon
        if discount_amount == 0 and coupon_code:
            try:
                coupon = Coupon.objects.get(code=coupon_code, is_active=True)
                if coupon.coupon_type == 'percentage':
                    discount_amount = (subtotal * float(coupon.discount_value)) / 100
                else:
                    discount_amount = float(coupon.discount_value)
                if discount_amount > subtotal:
                    discount_amount = subtotal
                final_amount = subtotal - discount_amount
            except:
                pass
        
        booking_data = {
            'schedule_id': schedule.id,
            'origin': request.POST.get('origin'),
            'destination': request.POST.get('destination'),
            'distance': int(request.POST.get('distance', 0)),
            'selected_seats': selected_seats,
            'passengers': passengers,
            'seat_prices': seat_prices,
            'subtotal': subtotal,
            'coupon_code': coupon_code,
            'discount_amount': discount_amount,
            'final_amount': final_amount,
            'phone': request.POST.get('phone', ''),
            'email': request.POST.get('email', ''),
        }
        
        request.session['booking_data'] = booking_data
        
        return render(request, 'main/payment.html', {
            'booking_data': booking_data,
            'subtotal': subtotal,
            'razorpay_key': settings.RAZORPAY_KEY_ID
        })
    
    return redirect('search_buses')

@login_required(login_url='user_login')
def my_bookings(request):
    bookings = Booking.objects.filter(user=request.user).order_by('-booking_date')
    return render(request, 'main/my_bookings.html', {'bookings': bookings})

@login_required(login_url='user_login')
def booking_status(request, booking_id):
    booking = get_object_or_404(Booking, id=booking_id, user=request.user)
    return render(request, 'main/booking_status.html', {'booking': booking})

@login_required(login_url='user_login')
def retry_payment(request, booking_id):
    booking = get_object_or_404(Booking, id=booking_id, user=request.user)
    request.session['retry_booking_id'] = booking.id
    return render(request, 'main/retry_payment.html', {'booking': booking, 'razorpay_key': settings.RAZORPAY_KEY_ID})

# ========== VENDOR VIEWS ==========

@login_required(login_url='vendor_login')
def vendor_dashboard(request):
    if not hasattr(request.user, 'profile') or request.user.profile.user_type != 'vendor':
        return redirect('vendor_login')
    
    buses = Bus.objects.filter(vendor=request.user)
    total_bookings = Booking.objects.filter(schedule__bus__vendor=request.user).count()
    total_earning = Booking.objects.filter(schedule__bus__vendor=request.user, payment_status='completed').aggregate(total=Sum('final_amount'))['total'] or 0
    coupons = Coupon.objects.filter(vendor=request.user)
    
    return render(request, 'main/vendor_dashboard.html', {
        'buses': buses,
        'total_buses': buses.count(),
        'total_bookings': total_bookings,
        'total_earning': total_earning,
        'coupons': coupons,
        'today': date.today()
    })

@login_required(login_url='vendor_login')
def add_bus(request):
    if request.method == 'POST':
        Bus.objects.create(
            vendor=request.user,
            bus_number=request.POST.get('bus_number'),
            bus_name=request.POST.get('bus_name'),
            bus_type=request.POST.get('bus_type'),
            total_sitting_seats=request.POST.get('total_sitting_seats', 30),
            total_sleeper_seats=request.POST.get('total_sleeper_seats', 10),
            sitting_price_per_km=request.POST.get('sitting_price_per_km', 2.5),
            sleeper_price_per_km=request.POST.get('sleeper_price_per_km', 4.0)
        )
        messages.success(request, "Bus added successfully!")
        return redirect('vendor_dashboard')
    return render(request, 'main/add_bus.html')

@login_required(login_url='vendor_login')
def edit_bus(request, bus_id):
    bus = get_object_or_404(Bus, id=bus_id, vendor=request.user)
    if request.method == 'POST':
        bus.bus_number = request.POST.get('bus_number')
        bus.bus_name = request.POST.get('bus_name')
        bus.bus_type = request.POST.get('bus_type')
        bus.total_sitting_seats = request.POST.get('total_sitting_seats')
        bus.total_sleeper_seats = request.POST.get('total_sleeper_seats')
        bus.sitting_price_per_km = request.POST.get('sitting_price_per_km')
        bus.sleeper_price_per_km = request.POST.get('sleeper_price_per_km')
        bus.save()
        messages.success(request, "Bus updated successfully!")
        return redirect('vendor_dashboard')
    return render(request, 'main/edit_bus.html', {'bus': bus})

@login_required(login_url='vendor_login')
def delete_bus(request, bus_id):
    bus = get_object_or_404(Bus, id=bus_id, vendor=request.user)
    bus.delete()
    messages.success(request, "Bus deleted successfully!")
    return redirect('vendor_dashboard')

@login_required(login_url='vendor_login')
def add_route(request):
    if request.method == 'POST':
        route = Route.objects.create(
            origin=request.POST.get('origin'),
            destination=request.POST.get('destination'),
            total_distance=request.POST.get('total_distance', 0)
        )
        i = 0
        while True:
            stop_name = request.POST.get(f'stop_name_{i}')
            if not stop_name:
                break
            RouteStop.objects.create(
                route=route,
                stop_name=stop_name,
                distance_from_origin=request.POST.get(f'stop_distance_{i}', 0),
                stop_time=request.POST.get(f'stop_time_{i}')
            )
            i += 1
        messages.success(request, f"Route added with {i} stops!")
        return redirect('manage_routes')
    return render(request, 'main/add_route.html')

@login_required(login_url='vendor_login')
def manage_routes(request):
    routes = Route.objects.all().prefetch_related('stops')
    return render(request, 'main/manage_routes.html', {'routes': routes})

@login_required(login_url='vendor_login')
def delete_route(request, route_id):
    route = get_object_or_404(Route, id=route_id)
    route.delete()
    messages.success(request, "Route deleted!")
    return redirect('manage_routes')

@login_required(login_url='vendor_login')
def add_schedule(request):
    buses = Bus.objects.filter(vendor=request.user)
    routes = Route.objects.all()
    
    if request.method == 'POST':
        schedule = RouteSchedule.objects.create(
            bus_id=request.POST.get('bus_id'),
            route_id=request.POST.get('route_id'),
            departure_time=request.POST.get('departure_time'),
            arrival_time=request.POST.get('arrival_time'),
            travel_date=request.POST.get('travel_date')
        )
        bus = Bus.objects.get(id=request.POST.get('bus_id'))
        for i in range(1, bus.total_sitting_seats + 1):
            Seat.objects.create(schedule=schedule, seat_number=f"S{i}", seat_type='sitting')
        for i in range(1, bus.total_sleeper_seats + 1):
            Seat.objects.create(schedule=schedule, seat_number=f"SL{i}", seat_type='sleeper')
        messages.success(request, "Schedule added!")
        return redirect('vendor_dashboard')
    return render(request, 'main/add_schedule.html', {'buses': buses, 'routes': routes})

@login_required(login_url='vendor_login')
def edit_schedule(request, schedule_id):
    schedule = get_object_or_404(RouteSchedule, id=schedule_id, bus__vendor=request.user)
    buses = Bus.objects.filter(vendor=request.user)
    routes = Route.objects.all()
    
    if request.method == 'POST':
        schedule.bus_id = request.POST.get('bus_id')
        schedule.route_id = request.POST.get('route_id')
        schedule.departure_time = request.POST.get('departure_time')
        schedule.arrival_time = request.POST.get('arrival_time')
        schedule.travel_date = request.POST.get('travel_date')
        schedule.save()
        messages.success(request, "Schedule updated!")
        return redirect('vendor_dashboard')
    return render(request, 'main/edit_schedule.html', {'schedule': schedule, 'buses': buses, 'routes': routes})

@login_required(login_url='vendor_login')
def delete_schedule(request, schedule_id):
    schedule = get_object_or_404(RouteSchedule, id=schedule_id, bus__vendor=request.user)
    schedule.delete()
    messages.success(request, "Schedule deleted!")
    return redirect('vendor_dashboard')

@login_required(login_url='vendor_login')
def view_bookings(request, bus_id=None):
    if bus_id:
        bookings = Booking.objects.filter(schedule__bus_id=bus_id)
        bus = get_object_or_404(Bus, id=bus_id)
    else:
        bookings = Booking.objects.filter(schedule__bus__vendor=request.user)
        bus = None
    return render(request, 'main/vendor_bookings.html', {'bookings': bookings, 'bus': bus})

@login_required(login_url='vendor_login')
def view_schedule_bookings(request, schedule_id):
    schedule = get_object_or_404(RouteSchedule, id=schedule_id)
    bookings = Booking.objects.filter(schedule=schedule)
    return render(request, 'main/schedule_bookings.html', {'schedule': schedule, 'bookings': bookings})

# ========== COUPON MANAGEMENT ==========

@login_required(login_url='vendor_login')
def manage_coupons(request):
    coupons = Coupon.objects.filter(vendor=request.user)
    return render(request, 'main/manage_coupons.html', {'coupons': coupons})

@login_required(login_url='vendor_login')
def add_coupon(request):
    if request.method == 'POST':
        Coupon.objects.create(
            vendor=request.user,
            code=request.POST.get('code').upper(),
            coupon_type=request.POST.get('coupon_type'),
            discount_value=request.POST.get('discount_value'),
            min_order_amount=request.POST.get('min_order_amount', 0),
            valid_from=request.POST.get('valid_from'),
            valid_to=request.POST.get('valid_to'),
            usage_limit=request.POST.get('usage_limit', 100)
        )
        messages.success(request, "Coupon added!")
        return redirect('manage_coupons')
    return render(request, 'main/add_coupon.html')

@login_required(login_url='vendor_login')
def edit_coupon(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id, vendor=request.user)
    if request.method == 'POST':
        coupon.code = request.POST.get('code').upper()
        coupon.coupon_type = request.POST.get('coupon_type')
        coupon.discount_value = request.POST.get('discount_value')
        coupon.min_order_amount = request.POST.get('min_order_amount', 0)
        coupon.valid_from = request.POST.get('valid_from')
        coupon.valid_to = request.POST.get('valid_to')
        coupon.usage_limit = request.POST.get('usage_limit', 100)
        coupon.is_active = request.POST.get('is_active') == 'on'
        coupon.save()
        messages.success(request, "Coupon updated!")
        return redirect('manage_coupons')
    return render(request, 'main/edit_coupon.html', {'coupon': coupon})

@login_required(login_url='vendor_login')
def delete_coupon(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id, vendor=request.user)
    coupon.delete()
    messages.success(request, "Coupon deleted!")
    return redirect('manage_coupons')

# ========== API ENDPOINTS ==========

def validate_coupon_api(request):
    code = request.GET.get('code', '').upper()
    amount = float(request.GET.get('amount', 0))
    
    try:
        coupon = Coupon.objects.get(code=code, is_active=True)
        if coupon.is_valid():
            if amount >= float(coupon.min_order_amount):
                return JsonResponse({'valid': True, 'type': coupon.coupon_type, 'value': float(coupon.discount_value)})
            return JsonResponse({'valid': False, 'message': f'Minimum ₹{coupon.min_order_amount}'})
        return JsonResponse({'valid': False, 'message': 'Coupon expired'})
    except Coupon.DoesNotExist:
        return JsonResponse({'valid': False, 'message': 'Invalid coupon'})

@csrf_exempt
def create_order_api(request):
    if request.method == 'POST':
        data = json.loads(request.body)
        amount = int(float(data['amount']) * 100)
        order = razorpay_client.order.create({'amount': amount, 'currency': 'INR', 'payment_capture': 1})
        return JsonResponse({'success': True, 'order_id': order['id'], 'amount': amount, 'key': settings.RAZORPAY_KEY_ID})

@csrf_exempt
def verify_payment_api(request):
    if request.method == 'POST':
        data = json.loads(request.body)
        try:
            razorpay_client.utility.verify_payment_signature(data)
            retry_id = request.session.get('retry_booking_id')
            
            if retry_id:
                booking = get_object_or_404(Booking, id=retry_id)
                for passenger in booking.passengers.all():
                    seat = Seat.objects.get(schedule=booking.schedule, seat_number=passenger.seat_number)
                    seat.status = 'booked'
                    seat.save()
                    passenger.seat = seat
                    passenger.save()
                booking.payment_id = data.get('razorpay_payment_id')
                booking.payment_status = 'completed'
                booking.booking_status = 'confirmed'
                booking.save()
                request.session.pop('retry_booking_id', None)
                return JsonResponse({'success': True, 'booking_id': booking.id})
            else:
                booking_data = request.session.get('booking_data')
                schedule = get_object_or_404(RouteSchedule, id=booking_data['schedule_id'])
                
                booking = Booking.objects.create(
                    user=request.user, schedule=schedule, travel_date=schedule.travel_date,
                    boarding_stop=booking_data['origin'], dropping_stop=booking_data['destination'],
                    journey_distance=booking_data['distance'], total_amount=booking_data['subtotal'],
                    discount_amount=booking_data['discount_amount'], final_amount=booking_data['final_amount'],
                    coupon_code=booking_data.get('coupon_code', ''), payment_id=data.get('razorpay_payment_id'),
                    payment_status='completed', booking_status='confirmed'
                )
                
                for i, p in enumerate(booking_data['passengers']):
                    seat = Seat.objects.get(schedule=schedule, seat_number=p['seat_number'])
                    seat.status = 'booked'
                    seat.save()
                    BookingPassenger.objects.create(
                        booking=booking, seat=seat, seat_number=p['seat_number'],
                        passenger_name=p['name'], passenger_age=p['age'],
                        passenger_gender=p['gender'], seat_price=booking_data['seat_prices'][i]
                    )
                
                if booking_data.get('coupon_code'):
                    try:
                        coupon = Coupon.objects.get(code=booking_data['coupon_code'])
                        coupon.used_count += 1
                        coupon.save()
                    except: pass
                
                Seat.objects.filter(schedule=schedule, status='hold').update(status='available', hold_expiry=None)
                request.session.pop('booking_data', None)
                request.session.pop('booking_session', None)
                return JsonResponse({'success': True, 'booking_id': booking.id})
                
        except Exception as e:
            retry_id = request.session.get('retry_booking_id')
            if retry_id:
                booking = get_object_or_404(Booking, id=retry_id)
                booking.payment_status = 'failed'
                booking.save()
                return JsonResponse({'success': False, 'error': str(e), 'booking_id': booking.id})
            else:
                booking_data = request.session.get('booking_data')
                if booking_data:
                    schedule = get_object_or_404(RouteSchedule, id=booking_data['schedule_id'])
                    booking = Booking.objects.create(
                        user=request.user, schedule=schedule, travel_date=schedule.travel_date,
                        boarding_stop=booking_data['origin'], dropping_stop=booking_data['destination'],
                        journey_distance=booking_data['distance'], total_amount=booking_data['subtotal'],
                        discount_amount=booking_data['discount_amount'], final_amount=booking_data['final_amount'],
                        coupon_code=booking_data.get('coupon_code', ''), payment_status='failed', booking_status='pending'
                    )
                    for i, p in enumerate(booking_data['passengers']):
                        BookingPassenger.objects.create(
                            booking=booking, seat_number=p['seat_number'], passenger_name=p['name'],
                            passenger_age=p['age'], passenger_gender=p['gender'], seat_price=booking_data['seat_prices'][i]
                        )
                    Seat.objects.filter(schedule=schedule, status='hold').update(status='available', hold_expiry=None)
                    request.session.pop('booking_data', None)
                    return JsonResponse({'success': False, 'error': str(e), 'booking_id': booking.id})
            return JsonResponse({'success': False, 'error': str(e)})



@csrf_exempt
def verify_upi_payment_api(request):
    """Verify UPI payment and create booking"""
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            booking_data = request.session.get('booking_data')
            
            if not booking_data:
                return JsonResponse({'success': False, 'error': 'No booking data found'})
            
            schedule = get_object_or_404(RouteSchedule, id=booking_data['schedule_id'])
            
            # Check if seats are still on hold
            for seat_num in booking_data['selected_seats']:
                seat = Seat.objects.get(schedule=schedule, seat_number=seat_num)
                if seat.status != 'hold' and seat.status != 'available':
                    return JsonResponse({'success': False, 'error': f'Seat {seat_num} is no longer available'})
            
            # Create booking
            booking = Booking.objects.create(
                user=request.user,
                schedule=schedule,
                travel_date=schedule.travel_date,
                boarding_stop=booking_data['origin'],
                dropping_stop=booking_data['destination'],
                journey_distance=booking_data['distance'],
                total_amount=booking_data['subtotal'],
                discount_amount=booking_data['discount_amount'],
                final_amount=booking_data['final_amount'],
                coupon_code=booking_data.get('coupon_code', ''),
                payment_id=data.get('transaction_id'),
                payment_status='completed',
                booking_status='confirmed'
            )
            
            # Create passengers and book seats
            for i, passenger in enumerate(booking_data['passengers']):
                seat = Seat.objects.get(schedule=schedule, seat_number=passenger['seat_number'])
                seat.status = 'booked'
                seat.hold_expiry = None
                seat.save()
                
                BookingPassenger.objects.create(
                    booking=booking,
                    seat=seat,
                    seat_number=passenger['seat_number'],
                    passenger_name=passenger['name'],
                    passenger_age=passenger['age'],
                    passenger_gender=passenger['gender'],
                    seat_price=booking_data['seat_prices'][i]
                )
            
            # Update coupon usage
            if booking_data.get('coupon_code'):
                try:
                    coupon = Coupon.objects.get(code=booking_data['coupon_code'])
                    coupon.used_count += 1
                    coupon.save()
                except:
                    pass
            
            # Clear holds
            Seat.objects.filter(schedule=schedule, status='hold').update(status='available', hold_expiry=None)
            
            # Clear session
            request.session.pop('booking_data', None)
            request.session.pop('booking_session', None)
            request.session.pop('held_seats', None)
            request.session.pop('hold_expiry', None)
            
            return JsonResponse({'success': True, 'booking_id': booking.id})
            
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})