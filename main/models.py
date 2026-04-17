from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from datetime import datetime, timedelta
from django.utils import timezone

class UserProfile(models.Model):
    USER_TYPES = [('user', 'User'), ('vendor', 'Vendor')]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    user_type = models.CharField(max_length=10, choices=USER_TYPES, default='user')
    phone = models.CharField(max_length=15)
    address = models.TextField(blank=True)
    
    def __str__(self):
        return f"{self.user.username}"

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    if not hasattr(instance, 'profile'):
        UserProfile.objects.create(user=instance)

class Route(models.Model):
    name = models.CharField(max_length=200, blank=True)
    origin = models.CharField(max_length=100)
    destination = models.CharField(max_length=100)
    total_distance = models.PositiveIntegerField(default=0)
    
    def save(self, *args, **kwargs):
        self.name = f"{self.origin} to {self.destination}"
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.origin} → {self.destination}"
    
    def get_all_stops(self):
        stops = list(self.stops.all().order_by('distance_from_origin'))
        all_stops = [{'name': self.origin, 'distance': 0, 'time': None}]
        for stop in stops:
            all_stops.append({'name': stop.stop_name, 'distance': stop.distance_from_origin, 'time': stop.stop_time})
        all_stops.append({'name': self.destination, 'distance': self.total_distance, 'time': None})
        return all_stops

class RouteStop(models.Model):
    route = models.ForeignKey(Route, on_delete=models.CASCADE, related_name='stops')
    stop_name = models.CharField(max_length=100)
    distance_from_origin = models.PositiveIntegerField(default=0)
    stop_time = models.TimeField(null=True, blank=True)
    
    class Meta:
        ordering = ['distance_from_origin']
    
    def __str__(self):
        return f"{self.stop_name} ({self.distance_from_origin}km)"

class Bus(models.Model):
    BUS_TYPES = [('AC', 'AC'), ('Non-AC', 'Non-AC')]
    vendor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='buses')
    bus_number = models.CharField(max_length=20, unique=True)
    bus_name = models.CharField(max_length=100)
    bus_type = models.CharField(max_length=10, choices=BUS_TYPES)
    total_sitting_seats = models.IntegerField(default=30)
    total_sleeper_seats = models.IntegerField(default=10)
    is_active = models.BooleanField(default=True)
    sitting_price_per_km = models.DecimalField(max_digits=10, decimal_places=2, default=2.5)
    sleeper_price_per_km = models.DecimalField(max_digits=10, decimal_places=2, default=4.0)
    
    def __str__(self):
        return f"{self.bus_name} ({self.bus_number})"

class RouteSchedule(models.Model):
    bus = models.ForeignKey(Bus, on_delete=models.CASCADE, related_name='schedules')
    route = models.ForeignKey(Route, on_delete=models.CASCADE)
    departure_time = models.TimeField()
    arrival_time = models.TimeField()
    travel_date = models.DateField()
    
    def __str__(self):
        return f"{self.bus.bus_name} - {self.route.origin} to {self.route.destination} on {self.travel_date}"
    
    def get_price_between_stops(self, origin, destination, seat_type):
        from_dist = 0
        to_dist = self.route.total_distance
        
        for stop in self.route.stops.all():
            if stop.stop_name == origin:
                from_dist = stop.distance_from_origin
            if stop.stop_name == destination:
                to_dist = stop.distance_from_origin
        
        if origin == self.route.origin:
            from_dist = 0
        if destination == self.route.destination:
            to_dist = self.route.total_distance
        
        distance = abs(to_dist - from_dist)
        if seat_type == 'sitting':
            return distance * float(self.bus.sitting_price_per_km)
        return distance * float(self.bus.sleeper_price_per_km)

class Seat(models.Model):
    SEAT_TYPES = [('sitting', 'Sitting'), ('sleeper', 'Sleeper')]
    SEAT_STATUS = [('available', 'Available'), ('booked', 'Booked'), ('hold', 'Hold')]
    
    schedule = models.ForeignKey(RouteSchedule, on_delete=models.CASCADE, related_name='seats')
    seat_number = models.CharField(max_length=10)
    seat_type = models.CharField(max_length=10, choices=SEAT_TYPES)
    status = models.CharField(max_length=10, choices=SEAT_STATUS, default='available')
    hold_expiry = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        unique_together = ('schedule', 'seat_number')
    
    def __str__(self):
        return f"Seat {self.seat_number}"

class Coupon(models.Model):
    COUPON_TYPES = [('percentage', 'Percentage'), ('fixed', 'Fixed Amount')]
    vendor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='coupons')
    code = models.CharField(max_length=50, unique=True)
    coupon_type = models.CharField(max_length=10, choices=COUPON_TYPES, default='percentage')
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    min_order_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    valid_from = models.DateField()
    valid_to = models.DateField()
    usage_limit = models.IntegerField(default=100)
    used_count = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    
    def __str__(self):
        return f"{self.code}"
    
    def is_valid(self):
        today = datetime.now().date()
        return (self.is_active and self.valid_from <= today <= self.valid_to and self.used_count < self.usage_limit)

class Booking(models.Model):
    PAYMENT_STATUS = [('pending', 'Pending'), ('completed', 'Completed'), ('failed', 'Failed')]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookings')
    booking_id = models.CharField(max_length=20, unique=True, blank=True)
    booking_date = models.DateTimeField(auto_now_add=True)
    travel_date = models.DateField()
    schedule = models.ForeignKey(RouteSchedule, on_delete=models.CASCADE)
    boarding_stop = models.CharField(max_length=100)
    dropping_stop = models.CharField(max_length=100)
    journey_distance = models.PositiveIntegerField(default=0)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_amount = models.DecimalField(max_digits=10, decimal_places=2)
    coupon_code = models.CharField(max_length=50, blank=True, null=True)
    payment_id = models.CharField(max_length=100, blank=True, null=True)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default='pending')
    booking_status = models.CharField(max_length=20, default='pending')
    retry_count = models.IntegerField(default=0)
    
    def save(self, *args, **kwargs):
        if not self.booking_id:
            self.booking_id = f"BK{datetime.now().strftime('%Y%m%d%H%M%S')}{self.user.id}"
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"Booking #{self.booking_id}"

class BookingPassenger(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='passengers')
    seat = models.ForeignKey(Seat, on_delete=models.SET_NULL, null=True, blank=True)
    seat_number = models.CharField(max_length=10)
    passenger_name = models.CharField(max_length=100)
    passenger_age = models.IntegerField()
    passenger_gender = models.CharField(max_length=10)
    seat_price = models.DecimalField(max_digits=10, decimal_places=2)
    
    def __str__(self):
        return f"{self.passenger_name} - {self.seat_number}"