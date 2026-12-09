"""
MediNear AI 3.0 — Smart Healthcare Super App
SQLAlchemy Database Models and Siliguri Location-Aware Seed Data
Includes:
- Quick-commerce medicine catalogue & dedicated pharmacy inventory
- Cart, checkout, order state machine & fulfilment tracking
- Prescription upload and verification workflow
- Doctors, Hospitals, and Diagnostic Lab testing
- Delivery assignment and in-app notifications
- Audit logs and payment tracking
"""

import os
import json
import math
from datetime import datetime, timezone
from sqlalchemy.ext.hybrid import hybrid_property
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

def get_utc_now():
    """Returns current UTC timestamp as timezone-naive datetime for SQLite compatibility."""
    return datetime.now(timezone.utc).replace(tzinfo=None)

def calculate_haversine_distance(lat1, lon1, lat2, lon2):
    """
    Calculates great-circle distance between two geographic coordinates in kilometers.
    Returns float rounded to 2 decimal places, or None if coordinates are missing.
    """
    if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
        return None
    try:
        lat1, lon1, lat2, lon2 = float(lat1), float(lon1), float(lat2), float(lon2)
    except (ValueError, TypeError):
        return None

    # Earth radius in kilometers
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2.0) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(R * c, 2)

db = SQLAlchemy()

# -----------------------------------------------------------------------------
# Siliguri Geo-Context & Locality Registry
# -----------------------------------------------------------------------------
SILIGURI_DEFAULT_COORDS = {
    "lat": 26.7271,
    "lng": 88.4312,
    "city": "Siliguri",
    "district": "Darjeeling & Jalpaiguri",
    "state": "West Bengal",
    "country": "India"
}

SILIGURI_LOCALITIES = [
    {"name": "Sevoke Road", "lat": 26.7360, "lng": 88.4325, "desc": "Commercial & Multi-Specialty Medical Hub"},
    {"name": "Hill Cart Road", "lat": 26.7195, "lng": 88.4240, "desc": "Central Siliguri & District Hospital Corridor"},
    {"name": "Pradhan Nagar", "lat": 26.7320, "lng": 88.4190, "desc": "Siliguri Junction & Clinics Area"},
    {"name": "Hakim Para", "lat": 26.7120, "lng": 88.4330, "desc": "Court More, Diagnostics & Hospital Zone"},
    {"name": "Matigara", "lat": 26.7145, "lng": 88.3780, "desc": "Super-Specialty Hospitals & NH31 Corridor"},
    {"name": "Salugara", "lat": 26.7650, "lng": 88.4680, "desc": "Northeast Corridor / Sevoke Road Ext."},
    {"name": "Bhaktinagar", "lat": 26.7410, "lng": 88.4520, "desc": "Checkpost / Eastern Residential & Clinics"},
    {"name": "Champasari", "lat": 26.7510, "lng": 88.4110, "desc": "Northwest Residential & Foothills Belt"},
    {"name": "Shiv Mandir", "lat": 26.6980, "lng": 88.3560, "desc": "NBMCH Medical College & University Zone"},
    {"name": "Bagdogra", "lat": 26.6930, "lng": 88.3180, "desc": "Airport Transit Hub & Suburban Gateway"}
]

# -----------------------------------------------------------------------------
# User Model (Patients, Pharmacy Staff, Doctors, Delivery, Administrators)
# -----------------------------------------------------------------------------
class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(30), default='patient', nullable=False)  # 'patient'/'customer', 'pharmacy_staff', 'healthcare_provider', 'delivery_operator', 'admin'
    blood_group = db.Column(db.String(15), default='Not Specified')
    emergency_contact = db.Column(db.String(50), default='+91 98320 00000')
    pharmacy_id = db.Column(db.Integer, db.ForeignKey('pharmacies.id'), nullable=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctors.id'), nullable=True)
    failed_login_attempts = db.Column(db.Integer, default=0, nullable=False)
    locked_until = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    # Relationships
    appointments = db.relationship('Appointment', backref='user', lazy=True, cascade='all, delete-orphan')
    addresses = db.relationship('Address', backref='user', lazy=True, cascade='all, delete-orphan')
    prescriptions = db.relationship('Prescription', foreign_keys='Prescription.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    orders = db.relationship('Order', foreign_keys='Order.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    lab_bookings = db.relationship('LabBooking', backref='user', lazy=True, cascade='all, delete-orphan')
    notifications = db.relationship('Notification', backref='user', lazy=True, cascade='all, delete-orphan')
    favorites = db.relationship('Favorite', backref='user', lazy=True, cascade='all, delete-orphan')
    health_profile = db.relationship('PatientHealthProfile', backref='user', uselist=False, cascade='all, delete-orphan')
    family_members = db.relationship('FamilyMember', foreign_keys='FamilyMember.primary_user_id', backref='primary_user', lazy=True, cascade='all, delete-orphan')
    medical_reports = db.relationship('MedicalReport', foreign_keys='MedicalReport.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    medicine_schedules = db.relationship('MedicineSchedule', foreign_keys='MedicineSchedule.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    consultations_as_patient = db.relationship('ConsultationSession', foreign_keys='ConsultationSession.patient_user_id', backref='patient_user', lazy=True)
    health_chat_messages = db.relationship('HealthChatHistory', foreign_keys='HealthChatHistory.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    scanned_prescriptions = db.relationship('ScannedPrescription', foreign_keys='ScannedPrescription.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    timeline_events = db.relationship('HealthTimelineEvent', foreign_keys='HealthTimelineEvent.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    health_measurements = db.relationship('HealthMeasurement', foreign_keys='HealthMeasurement.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    wellness_logs = db.relationship('WellnessDailyLog', foreign_keys='WellnessDailyLog.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    sos_logs = db.relationship('EmergencySOSLog', foreign_keys='EmergencySOSLog.user_id', backref='user', lazy=True, cascade='all, delete-orphan')
    preventive_screenings = db.relationship('PreventiveScreening', foreign_keys='PreventiveScreening.user_id', backref='user', lazy=True, cascade='all, delete-orphan')

    @property
    def is_admin(self):
        return self.role == 'admin'

    @property
    def is_pharmacy(self):
        return self.role in ['pharmacy_staff', 'admin']

    @property
    def is_delivery(self):
        return self.role in ['delivery_operator', 'admin']

    @property
    def is_doctor(self):
        return self.role in ['healthcare_provider', 'admin']

    def set_password(self, password: str):
        """Hashes password using secure Werkzeug pbkdf2 algorithm."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verifies entered password against stored hash."""
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "role": self.role,
            "blood_group": self.blood_group,
            "emergency_contact": self.emergency_contact,
            "pharmacy_id": self.pharmacy_id,
            "doctor_id": self.doctor_id,
            "created_at": self.created_at.isoformat() if self.created_at else None
        }

# -----------------------------------------------------------------------------
# User Delivery Address Model
# -----------------------------------------------------------------------------
class Address(db.Model):
    __tablename__ = 'addresses'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    label = db.Column(db.String(50), default="Home") # Home, Office, Other
    recipient_name = db.Column(db.String(120), nullable=False)
    recipient_phone = db.Column(db.String(20), nullable=False)
    street_address = db.Column(db.String(250), nullable=False)
    locality = db.Column(db.String(100), default="Sevoke Road", nullable=False, index=True)
    city = db.Column(db.String(80), default="Siliguri", nullable=False, index=True)
    pincode = db.Column(db.String(10), default="734001")
    landmark = db.Column(db.String(150), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    is_default = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "label": self.label,
            "recipient_name": self.recipient_name,
            "recipient_phone": self.recipient_phone,
            "street_address": self.street_address,
            "locality": self.locality,
            "city": self.city,
            "pincode": self.pincode,
            "landmark": self.landmark,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "is_default": self.is_default
        }

# -----------------------------------------------------------------------------
# Doctor Model
# -----------------------------------------------------------------------------
class Doctor(db.Model):
    __tablename__ = 'doctors'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    specialty = db.Column(db.String(80), nullable=False, index=True)
    qualifications = db.Column(db.String(200), nullable=False)
    experience_years = db.Column(db.Integer, default=0)
    verification_status = db.Column(db.Boolean, default=True)
    clinic_name = db.Column(db.String(150), nullable=False)
    clinic_address = db.Column(db.String(250), nullable=False)
    locality = db.Column(db.String(100), default="Sevoke Road", nullable=False, index=True)
    city = db.Column(db.String(80), default="Siliguri", nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    distance_km = db.Column(db.Float, default=1.0)
    consultation_fee = db.Column(db.Integer, nullable=True)
    rating = db.Column(db.Float, default=4.5)
    reviews_count = db.Column(db.Integer, default=0)
    available_today = db.Column(db.Boolean, default=True)
    availability_info = db.Column(db.String(120), default="Available Today: Inquire with clinic")
    _languages = db.Column('languages', db.String(150), default="English, Bengali, Hindi")
    about = db.Column(db.Text, nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    avatar = db.Column(db.String(200), default="/static/images/doctor-placeholder.svg")
    is_sample_data = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    # Relationships
    appointments = db.relationship('Appointment', backref='doctor', lazy=True, cascade='all, delete-orphan')
    consultations = db.relationship('ConsultationSession', foreign_keys='ConsultationSession.doctor_id', backref='doctor', lazy=True)

    @hybrid_property
    def languages(self):
        """Returns languages as a clean list for templates."""
        if not self._languages:
            return ["English", "Bengali", "Hindi"]
        if isinstance(self._languages, list):
            return self._languages
        return [l.strip() for l in str(self._languages).split(",") if l.strip()]

    @languages.setter
    def languages(self, val):
        if isinstance(val, (list, tuple)):
            self._languages = ", ".join(val)
        else:
            self._languages = str(val) if val is not None else "English, Bengali, Hindi"

    @languages.expression
    def languages(cls):
        return cls._languages

    @property
    def languages_list(self):
        return self.languages

    @hybrid_property
    def address(self):
        return self.clinic_address

    @address.setter
    def address(self, val):
        self.clinic_address = str(val) if val is not None else ""

    @hybrid_property
    def contact(self):
        return self.phone

    @contact.setter
    def contact(self, val):
        self.phone = str(val) if val is not None else ""

    @hybrid_property
    def demo_data_flag(self):
        return self.is_sample_data

    @demo_data_flag.setter
    def demo_data_flag(self, val):
        self.is_sample_data = bool(val)

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self, user_lat=None, user_lng=None):
        calc_dist = calculate_haversine_distance(user_lat, user_lng, self.latitude, self.longitude)
        dist = calc_dist if calc_dist is not None else self.distance_km

        return {
            "id": self.id,
            "name": self.name,
            "specialty": self.specialty,
            "qualifications": self.qualifications,
            "experience_years": self.experience_years,
            "verification_status": self.verification_status,
            "clinic_name": self.clinic_name,
            "clinic_address": self.clinic_address,
            "address": self.clinic_address,
            "locality": self.locality,
            "city": self.city,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "distance_km": dist,
            "consultation_fee": self.consultation_fee,
            "rating": self.rating,
            "reviews_count": self.reviews_count,
            "available_today": self.available_today,
            "availability_info": self.availability_info,
            "languages": self.languages,
            "about": self.about,
            "phone": self.phone,
            "contact": self.phone,
            "email": self.email,
            "avatar": self.avatar,
            "is_sample_data": self.is_sample_data,
            "demo_data_flag": self.is_sample_data
        }

# -----------------------------------------------------------------------------
# Hospital Model
# -----------------------------------------------------------------------------
class Hospital(db.Model):
    __tablename__ = 'hospitals'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    address = db.Column(db.String(250), nullable=False)
    locality = db.Column(db.String(100), default="Sevoke Road", nullable=False, index=True)
    city = db.Column(db.String(80), default="Siliguri", nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    distance_km = db.Column(db.Float, default=2.0)
    emergency_24x7 = db.Column(db.Boolean, default=True)
    icu_beds_available = db.Column(db.Integer, default=5)
    emergency_contact = db.Column(db.String(30), nullable=False)
    general_contact = db.Column(db.String(30), nullable=True)
    services_str = db.Column('services_str', db.Text, default="24x7 Emergency, ICU, Trauma Care")
    rating = db.Column(db.Float, default=4.5)
    verification_status = db.Column(db.Boolean, default=True)
    is_sample_data = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    @hybrid_property
    def services(self):
        if not self.services_str:
            return []
        if isinstance(self.services_str, list):
            return self.services_str
        return [s.strip() for s in str(self.services_str).split(",") if s.strip()]

    @services.setter
    def services(self, val):
        if isinstance(val, (list, tuple)):
            self.services_str = ", ".join(val)
        else:
            self.services_str = str(val) if val is not None else ""

    @services.expression
    def services(cls):
        return cls.services_str

    @hybrid_property
    def contact(self):
        return self.emergency_contact

    @hybrid_property
    def demo_data_flag(self):
        return self.is_sample_data

    def to_dict(self, user_lat=None, user_lng=None):
        calc_dist = calculate_haversine_distance(user_lat, user_lng, self.latitude, self.longitude)
        dist = calc_dist if calc_dist is not None else self.distance_km

        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "address": self.address,
            "locality": self.locality,
            "city": self.city,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "distance_km": dist,
            "emergency_24x7": self.emergency_24x7,
            "icu_beds_available": self.icu_beds_available,
            "emergency_contact": self.emergency_contact,
            "contact": self.emergency_contact,
            "general_contact": self.general_contact,
            "services": self.services,
            "rating": self.rating,
            "verification_status": self.verification_status,
            "is_sample_data": self.is_sample_data,
            "demo_data_flag": self.is_sample_data
        }

# -----------------------------------------------------------------------------
# Pharmacy Model
# -----------------------------------------------------------------------------
class Pharmacy(db.Model):
    __tablename__ = 'pharmacies'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    address = db.Column(db.String(250), nullable=False)
    locality = db.Column(db.String(100), default="Sevoke Road", nullable=False, index=True)
    city = db.Column(db.String(80), default="Siliguri", nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    distance_km = db.Column(db.Float, default=1.0)
    is_24x7 = db.Column(db.Boolean, default=True)
    home_delivery = db.Column(db.Boolean, default=True)
    contact = db.Column(db.String(30), nullable=False)
    license_number = db.Column(db.String(80), default="WB-SLG-PH-2026-001")
    opening_time = db.Column(db.String(20), default="08:00 AM")
    closing_time = db.Column(db.String(20), default="11:00 PM")
    is_active = db.Column(db.Boolean, default=True)
    rating = db.Column(db.Float, default=4.6)
    reviews_count = db.Column(db.Integer, default=50)
    stock_sample_json = db.Column(db.Text, nullable=True)
    last_updated_stock = db.Column(db.DateTime, default=get_utc_now)
    verification_status = db.Column(db.Boolean, default=True)
    is_sample_data = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    # Relationships
    inventories = db.relationship('MedicineInventory', backref='pharmacy', lazy=True, cascade='all, delete-orphan')
    pharmacy_inventories = db.relationship('PharmacyInventory', backref='pharmacy', lazy=True, cascade='all, delete-orphan')
    staff = db.relationship('User', backref='pharmacy', foreign_keys='User.pharmacy_id')

    @hybrid_property
    def inventory_updated_at(self):
        return self.last_updated_stock

    @hybrid_property
    def demo_data_flag(self):
        return self.is_sample_data

    @property
    def stock_sample(self):
        if self.inventories:
            return {inv.medicine_name: inv.stock_status for inv in self.inventories}
        if self.stock_sample_json:
            try:
                return json.loads(self.stock_sample_json)
            except Exception:
                return {}
        return {}

    @property
    def last_updated_display(self):
        if self.last_updated_stock:
            return self.last_updated_stock.strftime("%b %d, %I:%M %p")
        return "Contact pharmacy to confirm availability"

    def to_dict(self, user_lat=None, user_lng=None):
        calc_dist = calculate_haversine_distance(user_lat, user_lng, self.latitude, self.longitude)
        dist = calc_dist if calc_dist is not None else self.distance_km

        return {
            "id": self.id,
            "name": self.name,
            "address": self.address,
            "locality": self.locality,
            "city": self.city,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "distance_km": dist,
            "is_24x7": self.is_24x7,
            "home_delivery": self.home_delivery,
            "contact": self.contact,
            "license_number": self.license_number,
            "opening_time": self.opening_time,
            "closing_time": self.closing_time,
            "is_active": self.is_active,
            "rating": self.rating,
            "stock_sample": self.stock_sample,
            "last_updated_stock": self.last_updated_display,
            "inventory_updated_at": self.last_updated_display,
            "verification_status": self.verification_status,
            "is_sample_data": self.is_sample_data,
            "demo_data_flag": self.is_sample_data
        }

# -----------------------------------------------------------------------------
# Medicine Inventory Model (Legacy Compatibility)
# -----------------------------------------------------------------------------
class MedicineInventory(db.Model):
    __tablename__ = 'medicine_inventories'

    id = db.Column(db.Integer, primary_key=True)
    pharmacy_id = db.Column(db.Integer, db.ForeignKey('pharmacies.id'), nullable=False, index=True)
    medicine_name = db.Column(db.String(150), nullable=False, index=True)
    stock_status = db.Column(db.String(60), default='In Stock', nullable=False)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "pharmacy_id": self.pharmacy_id,
            "medicine_name": self.medicine_name,
            "stock_status": self.stock_status,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None
        }

# -----------------------------------------------------------------------------
# Medicine / Healthcare Product Model (Quick-Commerce Super App Catalogue)
# -----------------------------------------------------------------------------
class Product(db.Model):
    __tablename__ = 'products'

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    generic_name = db.Column(db.String(150), nullable=False, index=True)
    brand = db.Column(db.String(100), nullable=False, index=True)
    manufacturer = db.Column(db.String(150), nullable=True)
    category = db.Column(db.String(80), nullable=False, index=True)
    dosage_form = db.Column(db.String(50), default="Tablet")
    pack_size = db.Column(db.String(80), default="Strip of 10 tablets")
    description = db.Column(db.Text, nullable=True)
    usage_instructions = db.Column(db.Text, nullable=True)
    side_effects = db.Column(db.Text, nullable=True)
    base_mrp = db.Column(db.Float, nullable=False)
    selling_price = db.Column(db.Float, nullable=False)
    discount_percent = db.Column(db.Integer, default=10)
    image_url = db.Column(db.String(250), default="/static/images/medicine-placeholder.svg")
    is_prescription_required = db.Column(db.Boolean, default=False, index=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    inventories = db.relationship('PharmacyInventory', backref='product', lazy=True, cascade='all, delete-orphan')

    @property
    def total_stock_available(self):
        """Sum of available stock across all active participating pharmacies."""
        return sum(inv.available_stock for inv in self.inventories if inv.pharmacy and inv.pharmacy.is_active)

    @property
    def is_in_stock(self):
        return self.total_stock_available > 0

    def to_dict(self, user_lat=None, user_lng=None):
        return {
            "id": self.id,
            "sku": self.sku,
            "name": self.name,
            "generic_name": self.generic_name,
            "brand": self.brand,
            "manufacturer": self.manufacturer,
            "category": self.category,
            "dosage_form": self.dosage_form,
            "pack_size": self.pack_size,
            "description": self.description,
            "usage_instructions": self.usage_instructions,
            "side_effects": self.side_effects,
            "base_mrp": self.base_mrp,
            "selling_price": self.selling_price,
            "discount_percent": self.discount_percent,
            "image_url": self.image_url,
            "is_prescription_required": self.is_prescription_required,
            "is_in_stock": self.is_in_stock,
            "total_stock": self.total_stock_available
        }

    def get_generic_alternatives(self, limit: int = 4):
        """
        Queries database for alternative medicines with identical or equivalent active salt / generic composition.
        Generic alternatives must be suggestions for qualified pharmacist review, not automatic substitutions.
        """
        if not self.generic_name:
            return []
        primary_salt = self.generic_name.split()[0].strip() if self.generic_name else ""
        if len(primary_salt) < 3:
            return []
        
        return Product.query.filter(
            Product.id != self.id,
            Product.is_active == True,
            (Product.generic_name.ilike(f"%{primary_salt}%") | Product.category.ilike(f"%{self.category}%"))
        ).limit(limit).all()

# -----------------------------------------------------------------------------
# Dedicated Pharmacy Inventory Model (Multi-Pharmacy Stock & Price Association)
# -----------------------------------------------------------------------------
class PharmacyInventory(db.Model):
    __tablename__ = 'pharmacy_inventories'

    id = db.Column(db.Integer, primary_key=True)
    pharmacy_id = db.Column(db.Integer, db.ForeignKey('pharmacies.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    stock_quantity = db.Column(db.Integer, default=0, nullable=False)
    reserved_quantity = db.Column(db.Integer, default=0, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    is_available = db.Column(db.Boolean, default=True)
    reorder_threshold = db.Column(db.Integer, default=10)
    last_restocked_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    __table_args__ = (
        db.UniqueConstraint('pharmacy_id', 'product_id', name='uq_pharmacy_product'),
        db.CheckConstraint('stock_quantity >= 0', name='ck_inv_stock_nonneg'),
        db.CheckConstraint('reserved_quantity >= 0', name='ck_inv_reserved_nonneg'),
    )

    @property
    def available_stock(self):
        return max(0, (self.stock_quantity or 0) - (self.reserved_quantity or 0))

    @property
    def is_low_stock(self):
        return self.available_stock <= self.reorder_threshold

    def to_dict(self):
        return {
            "id": self.id,
            "pharmacy_id": self.pharmacy_id,
            "pharmacy_name": self.pharmacy.name if self.pharmacy else None,
            "pharmacy_locality": self.pharmacy.locality if self.pharmacy else None,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else None,
            "stock_quantity": self.stock_quantity,
            "reserved_quantity": self.reserved_quantity,
            "available_stock": self.available_stock,
            "unit_price": self.unit_price,
            "is_available": self.is_available,
            "is_low_stock": self.is_low_stock,
            "last_restocked_at": self.last_restocked_at.isoformat() if self.last_restocked_at else None
        }

# -----------------------------------------------------------------------------
# Cart & CartItem Models (Persistent & Multi-Pharmacy Fulfilment Aware)
# -----------------------------------------------------------------------------
class Cart(db.Model):
    __tablename__ = 'carts'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    session_id = db.Column(db.String(80), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    items = db.relationship('CartItem', backref='cart', lazy=True, cascade='all, delete-orphan')

    @property
    def total_items(self):
        return sum(item.quantity for item in self.items)

    @property
    def subtotal(self):
        return round(sum(item.quantity * item.unit_price for item in self.items), 2)

    @property
    def requires_prescription(self):
        return any(item.product.is_prescription_required for item in self.items if item.product)

    def to_dict(self):
        return {
            "id": self.id,
            "total_items": self.total_items,
            "subtotal": self.subtotal,
            "requires_prescription": self.requires_prescription,
            "items": [item.to_dict() for item in self.items]
        }

class CartItem(db.Model):
    __tablename__ = 'cart_items'

    id = db.Column(db.Integer, primary_key=True)
    cart_id = db.Column(db.Integer, db.ForeignKey('carts.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False, index=True)
    pharmacy_id = db.Column(db.Integer, db.ForeignKey('pharmacies.id'), nullable=False, index=True)
    quantity = db.Column(db.Integer, default=1, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    product = db.relationship('Product')
    pharmacy = db.relationship('Pharmacy')

    @property
    def total_price(self):
        return round(self.quantity * self.unit_price, 2)

    def to_dict(self):
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else "Medicine",
            "generic_name": self.product.generic_name if self.product else "",
            "brand": self.product.brand if self.product else "",
            "pack_size": self.product.pack_size if self.product else "",
            "image_url": self.product.image_url if self.product else "",
            "is_prescription_required": self.product.is_prescription_required if self.product else False,
            "pharmacy_id": self.pharmacy_id,
            "pharmacy_name": self.pharmacy.name if self.pharmacy else "Pharmacy",
            "pharmacy_locality": self.pharmacy.locality if self.pharmacy else "",
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "total_price": self.total_price
        }

# -----------------------------------------------------------------------------
# Prescription Model (Secure Storage Outside Static & Pharmacist Review Queue)
# -----------------------------------------------------------------------------
class Prescription(db.Model):
    __tablename__ = 'prescriptions'

    id = db.Column(db.Integer, primary_key=True)
    prescription_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    patient_name = db.Column(db.String(120), nullable=False)
    doctor_name = db.Column(db.String(120), nullable=True)
    file_path = db.Column(db.String(250), nullable=False)  # Private uploads/prescriptions
    original_filename = db.Column(db.String(200), nullable=False)
    file_type = db.Column(db.String(50), nullable=False)
    file_size = db.Column(db.Integer, default=0)
    status = db.Column(db.String(30), default='PENDING_VERIFICATION', index=True) # PENDING_VERIFICATION, APPROVED, REJECTED, INFO_REQUIRED
    extracted_text = db.Column(db.Text, nullable=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewer_notes = db.Column(db.Text, nullable=True)
    uploaded_at = db.Column(db.DateTime, default=get_utc_now)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True)

    reviewer = db.relationship('User', foreign_keys=[reviewer_id])

    @property
    def badge_class(self):
        s = (self.status or '').upper()
        if s == 'APPROVED':
            return 'bg-success text-white'
        elif s == 'REJECTED':
            return 'bg-danger text-white'
        elif s == 'INFO_REQUIRED':
            return 'bg-warning text-dark'
        return 'bg-secondary text-white'

    def to_dict(self):
        return {
            "id": self.id,
            "prescription_code": self.prescription_code,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "family_member_name": self.family_member.name if self.family_member else None,
            "patient_name": self.patient_name,
            "doctor_name": self.doctor_name,
            "original_filename": self.original_filename,
            "file_type": self.file_type,
            "file_size": self.file_size,
            "status": self.status,
            "badge_class": self.badge_class,
            "family_member_id": self.family_member_id,
            "family_member_name": self.family_member.name if self.family_member else None,
            "extracted_text": self.extracted_text,
            "reviewer_notes": self.reviewer_notes,
            "uploaded_at": self.uploaded_at.strftime("%b %d, %Y %I:%M %p") if self.uploaded_at else None,
            "reviewed_at": self.reviewed_at.strftime("%b %d, %Y %I:%M %p") if self.reviewed_at else None
        }

# -----------------------------------------------------------------------------
# Prescription Review Audit Model (Licensed Pharmacist Verification Trail)
# -----------------------------------------------------------------------------
class PrescriptionReview(db.Model):
    __tablename__ = 'prescription_reviews'

    id = db.Column(db.Integer, primary_key=True)
    prescription_id = db.Column(db.Integer, db.ForeignKey('prescriptions.id'), nullable=False, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    action = db.Column(db.String(30), nullable=False) # APPROVED, REJECTED, INFO_REQUIRED
    notes = db.Column(db.Text, nullable=True)
    reviewed_at = db.Column(db.DateTime, default=get_utc_now)

    prescription = db.relationship('Prescription', backref=db.backref('reviews', lazy=True, cascade='all, delete-orphan'))
    reviewer = db.relationship('User', foreign_keys=[reviewer_id])

    def to_dict(self):
        return {
            "id": self.id,
            "prescription_id": self.prescription_id,
            "reviewer_id": self.reviewer_id,
            "reviewer_name": self.reviewer.name if self.reviewer else "Licensed Pharmacist",
            "action": self.action,
            "notes": self.notes,
            "reviewed_at": self.reviewed_at.strftime("%b %d, %Y %I:%M %p") if self.reviewed_at else None
        }

# -----------------------------------------------------------------------------
# Order Model (Order State Machine: PLACED, ACCEPTED, PREPARING, etc.)
# -----------------------------------------------------------------------------
class Order(db.Model):
    __tablename__ = 'orders'

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(40), unique=True, nullable=False, index=True) # MN-ORD-2026-XXXX
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    delivery_address_id = db.Column(db.Integer, db.ForeignKey('addresses.id'), nullable=True)
    customer_name = db.Column(db.String(120), nullable=False)
    customer_phone = db.Column(db.String(20), nullable=False)
    customer_email = db.Column(db.String(120), nullable=True)
    delivery_address_text = db.Column(db.Text, nullable=False)
    delivery_locality = db.Column(db.String(100), default="Sevoke Road")
    delivery_city = db.Column(db.String(80), default="Siliguri")
    delivery_pincode = db.Column(db.String(10), default="734001")
    delivery_lat = db.Column(db.Float, nullable=True)
    delivery_lng = db.Column(db.Float, nullable=True)
    prescription_id = db.Column(db.Integer, db.ForeignKey('prescriptions.id'), nullable=True)
    requires_prescription = db.Column(db.Boolean, default=False)
    prescription_verified = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(40), default='PLACED', index=True)
    # Valid states:
    # 'PLACED', 'PENDING_VERIFICATION', 'ACCEPTED', 'PREPARING', 'READY_FOR_PICKUP',
    # 'DISPATCHED', 'DELIVERED', 'CANCELLED', 'REJECTED', 'REFUND_PENDING', 'REFUNDED'
    subtotal = db.Column(db.Float, nullable=False)
    delivery_fee = db.Column(db.Float, default=0.0)
    tax_amount = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, nullable=False)
    payment_status = db.Column(db.String(30), default='PENDING', index=True) # PENDING, SUCCESSFUL, FAILED, REFUNDED
    payment_method = db.Column(db.String(40), default='SIMULATED_UPI')
    inventory_reserved = db.Column(db.Boolean, default=True)
    cart_signature = db.Column(db.String(120), nullable=True, index=True)
    cancellation_reason = db.Column(db.Text, nullable=True)
    estimated_delivery_time = db.Column(db.String(60), default='Within 45-60 minutes')
    created_at = db.Column(db.DateTime, default=get_utc_now, index=True)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    # Relationships
    items = db.relationship('OrderItem', backref='order', lazy=True, cascade='all, delete-orphan')
    fulfilment_groups = db.relationship('FulfilmentGroup', backref='order', lazy=True, cascade='all, delete-orphan')
    events = db.relationship('OrderEvent', backref='order', lazy=True, cascade='all, delete-orphan', order_by='OrderEvent.created_at.asc()')
    delivery_assignment = db.relationship('DeliveryAssignment', backref='order', uselist=False, cascade='all, delete-orphan')
    payment = db.relationship('Payment', backref='order', uselist=False, cascade='all, delete-orphan')
    prescription = db.relationship('Prescription', foreign_keys=[prescription_id])

    @property
    def can_cancel(self):
        return self.status in ['PLACED', 'PENDING_VERIFICATION', 'ACCEPTED']

    @property
    def badge_class(self):
        s = (self.status or '').upper()
        if s == 'DELIVERED':
            return 'bg-success text-white'
        elif s in ['DISPATCHED', 'READY_FOR_PICKUP']:
            return 'bg-info text-dark'
        elif s in ['ACCEPTED', 'PREPARING']:
            return 'bg-primary text-white'
        elif s in ['PLACED', 'PENDING_VERIFICATION']:
            return 'bg-warning text-dark'
        elif s in ['CANCELLED', 'REJECTED']:
            return 'bg-danger text-white'
        return 'bg-secondary text-white'

    def to_dict(self):
        return {
            "id": self.id,
            "order_number": self.order_number,
            "customer_name": self.customer_name,
            "customer_phone": self.customer_phone,
            "delivery_address_text": self.delivery_address_text,
            "delivery_locality": self.delivery_locality,
            "status": self.status,
            "badge_class": self.badge_class,
            "subtotal": self.subtotal,
            "delivery_fee": self.delivery_fee,
            "tax_amount": self.tax_amount,
            "total_amount": self.total_amount,
            "payment_status": self.payment_status,
            "payment_method": self.payment_method,
            "requires_prescription": self.requires_prescription,
            "prescription_verified": self.prescription_verified,
            "estimated_delivery_time": self.estimated_delivery_time,
            "created_at": self.created_at.strftime("%b %d, %Y %I:%M %p") if self.created_at else None,
            "items_count": len(self.items),
            "can_cancel": self.can_cancel
        }

# -----------------------------------------------------------------------------
# Order Items Model
# -----------------------------------------------------------------------------
class OrderItem(db.Model):
    __tablename__ = 'order_items'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, index=True)
    fulfilment_group_id = db.Column(db.Integer, db.ForeignKey('fulfilment_groups.id'), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey('products.id'), nullable=False)
    pharmacy_id = db.Column(db.Integer, db.ForeignKey('pharmacies.id'), nullable=False)
    product_name = db.Column(db.String(150), nullable=False)
    generic_name = db.Column(db.String(150), nullable=True)
    quantity = db.Column(db.Integer, default=1, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    is_prescription_required = db.Column(db.Boolean, default=False)

    product = db.relationship('Product')
    pharmacy = db.relationship('Pharmacy')

    def to_dict(self):
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product_name,
            "generic_name": self.generic_name,
            "pharmacy_id": self.pharmacy_id,
            "pharmacy_name": self.pharmacy.name if self.pharmacy else None,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "total_price": self.total_price,
            "is_prescription_required": self.is_prescription_required
        }

# -----------------------------------------------------------------------------
# Fulfilment Group Model (Multi-Pharmacy Order Segregation)
# -----------------------------------------------------------------------------
class FulfilmentGroup(db.Model):
    __tablename__ = 'fulfilment_groups'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, index=True)
    pharmacy_id = db.Column(db.Integer, db.ForeignKey('pharmacies.id'), nullable=False, index=True)
    status = db.Column(db.String(30), default='PENDING') # PENDING, ACCEPTED, PREPARING, READY_FOR_PICKUP, DISPATCHED, DELIVERED, REJECTED
    pharmacy_notes = db.Column(db.Text, nullable=True)
    accepted_at = db.Column(db.DateTime, nullable=True)
    ready_at = db.Column(db.DateTime, nullable=True)
    dispatched_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)

    pharmacy = db.relationship('Pharmacy')
    items = db.relationship('OrderItem', backref='fulfilment_group', lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "order_id": self.order_id,
            "pharmacy_id": self.pharmacy_id,
            "pharmacy_name": self.pharmacy.name if self.pharmacy else None,
            "pharmacy_locality": self.pharmacy.locality if self.pharmacy else None,
            "status": self.status,
            "pharmacy_notes": self.pharmacy_notes,
            "items": [item.to_dict() for item in self.items]
        }

# -----------------------------------------------------------------------------
# Delivery Assignment Model (Rider Operations & Hyperlocal Tracking)
# -----------------------------------------------------------------------------
class DeliveryAssignment(db.Model):
    __tablename__ = 'delivery_assignments'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, unique=True, index=True)
    operator_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    rider_name = db.Column(db.String(120), default='Siliguri Express Rider')
    rider_phone = db.Column(db.String(20), default='+91 98320 54321')
    status = db.Column(db.String(40), default='ASSIGNED') # ASSIGNED, ARRIVED_AT_PHARMACY, PICKED_UP, OUT_FOR_DELIVERY, DELIVERED, FAILED
    pickup_address = db.Column(db.Text, nullable=False)
    delivery_address = db.Column(db.Text, nullable=False)
    delivery_instructions = db.Column(db.Text, nullable=True)
    proof_of_delivery = db.Column(db.String(150), nullable=True)
    current_lat = db.Column(db.Float, default=26.7360)
    current_lng = db.Column(db.Float, default=88.4325)
    assigned_at = db.Column(db.DateTime, default=get_utc_now)
    picked_up_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)

    operator = db.relationship('User', foreign_keys=[operator_id])

    def to_dict(self):
        return {
            "id": self.id,
            "order_id": self.order_id,
            "rider_name": self.rider_name,
            "rider_phone": self.rider_phone,
            "status": self.status,
            "pickup_address": self.pickup_address,
            "delivery_address": self.delivery_address,
            "delivery_instructions": self.delivery_instructions,
            "proof_of_delivery": self.proof_of_delivery,
            "current_lat": self.current_lat,
            "current_lng": self.current_lng,
            "assigned_at": self.assigned_at.strftime("%I:%M %p") if self.assigned_at else None,
            "delivered_at": self.delivered_at.strftime("%I:%M %p") if self.delivered_at else None
        }

# -----------------------------------------------------------------------------
# Order Event History Model (Audit Trail for Order Lifecycle)
# -----------------------------------------------------------------------------
class OrderEvent(db.Model):
    __tablename__ = 'order_events'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, index=True)
    from_status = db.Column(db.String(40), nullable=True)
    to_status = db.Column(db.String(40), nullable=False)
    triggered_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    event_type = db.Column(db.String(60), nullable=False) # STATUS_CHANGE, PRESCRIPTION_VERIFIED, PHARMACY_ACCEPTED, DISPATCHED, DELIVERED
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    triggered_by = db.relationship('User', foreign_keys=[triggered_by_id])

    def to_dict(self):
        return {
            "id": self.id,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "event_type": self.event_type,
            "message": self.message,
            "created_at": self.created_at.strftime("%b %d, %I:%M %p") if self.created_at else None
        }

# -----------------------------------------------------------------------------
# Payment & Payment Event Models (Idempotent Transaction Handling)
# -----------------------------------------------------------------------------
class Payment(db.Model):
    __tablename__ = 'payments'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False, unique=True, index=True)
    transaction_ref = db.Column(db.String(60), unique=True, nullable=False, index=True)
    gateway = db.Column(db.String(40), default='SIMULATED_GATEWAY')
    razorpay_order_id = db.Column(db.String(80), unique=True, nullable=True, index=True)
    razorpay_payment_id = db.Column(db.String(80), unique=True, nullable=True, index=True)
    razorpay_signature = db.Column(db.String(160), nullable=True)
    receipt = db.Column(db.String(80), nullable=True)
    failure_reason = db.Column(db.Text, nullable=True)
    amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), default='INR')
    status = db.Column(db.String(30), default='PENDING', index=True) # PENDING, SUCCESSFUL, FAILED, REFUND_PENDING, REFUNDED
    idempotency_key = db.Column(db.String(80), unique=True, nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    events = db.relationship('PaymentEvent', backref='payment', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            "id": self.id,
            "order_id": self.order_id,
            "transaction_ref": self.transaction_ref,
            "gateway": self.gateway,
            "razorpay_order_id": self.razorpay_order_id,
            "razorpay_payment_id": self.razorpay_payment_id,
            "receipt": self.receipt,
            "failure_reason": self.failure_reason,
            "amount": self.amount,
            "currency": self.currency,
            "status": self.status,
            "created_at": self.created_at.strftime("%b %d, %Y %I:%M %p") if self.created_at else None
        }

class PaymentEvent(db.Model):
    __tablename__ = 'payment_events'

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey('payments.id'), nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False)
    payload_json = db.Column(db.Text, nullable=True)
    signature = db.Column(db.String(120), nullable=True)
    is_processed = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

# -----------------------------------------------------------------------------
# Diagnostic Laboratory & Diagnostic Test Models (Siliguri Region)
# -----------------------------------------------------------------------------
class Laboratory(db.Model):
    __tablename__ = 'laboratories'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    address = db.Column(db.String(250), nullable=False)
    locality = db.Column(db.String(100), default="Sevoke Road", nullable=False, index=True)
    city = db.Column(db.String(80), default="Siliguri", nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    distance_km = db.Column(db.Float, default=1.5)
    contact = db.Column(db.String(30), nullable=False)
    accreditation = db.Column(db.String(100), default="NABL & ICMR Approved")
    rating = db.Column(db.Float, default=4.7)
    home_collection_enabled = db.Column(db.Boolean, default=True)
    opening_hours = db.Column(db.String(100), default="07:00 AM - 08:00 PM")
    is_sample_data = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    tests = db.relationship('LabTest', backref='laboratory', lazy=True, cascade='all, delete-orphan')

    def to_dict(self, user_lat=None, user_lng=None):
        calc_dist = calculate_haversine_distance(user_lat, user_lng, self.latitude, self.longitude)
        dist = calc_dist if calc_dist is not None else self.distance_km

        return {
            "id": self.id,
            "name": self.name,
            "address": self.address,
            "locality": self.locality,
            "city": self.city,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "distance_km": dist,
            "contact": self.contact,
            "accreditation": self.accreditation,
            "rating": self.rating,
            "home_collection_enabled": self.home_collection_enabled,
            "opening_hours": self.opening_hours,
            "tests_count": len(self.tests),
            "is_sample_data": self.is_sample_data
        }

class LabTest(db.Model):
    __tablename__ = 'lab_tests'

    id = db.Column(db.Integer, primary_key=True)
    lab_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), nullable=False, index=True)
    test_code = db.Column(db.String(40), index=True)
    test_name = db.Column(db.String(150), nullable=False, index=True)
    category = db.Column(db.String(80), nullable=False, index=True)
    # Categories: "Routine Blood Tests", "Diabetic Profiles", "Thyroid Care", "Lipid & Cardiac", "Liver & Kidney", "Full Body Checkup", "Radiology & Imaging"
    description = db.Column(db.Text, nullable=True)
    fasting_required = db.Column(db.Boolean, default=False)
    preparation_notes = db.Column(db.Text, nullable=True)
    mrp = db.Column(db.Float, nullable=False)
    price = db.Column(db.Float, nullable=False)
    turnaround_hours = db.Column(db.Integer, default=24)
    home_collection = db.Column(db.Boolean, default=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "lab_id": self.lab_id,
            "lab_name": self.laboratory.name if self.laboratory else None,
            "lab_locality": self.laboratory.locality if self.laboratory else None,
            "test_code": self.test_code,
            "test_name": self.test_name,
            "category": self.category,
            "description": self.description,
            "fasting_required": self.fasting_required,
            "preparation_notes": self.preparation_notes,
            "mrp": self.mrp,
            "price": self.price,
            "discount_percent": round((1 - self.price / self.mrp) * 100) if self.mrp > self.price else 0,
            "turnaround_hours": self.turnaround_hours,
            "home_collection": self.home_collection
        }

class LabBooking(db.Model):
    __tablename__ = 'lab_bookings'

    id = db.Column(db.Integer, primary_key=True)
    booking_ref = db.Column(db.String(30), unique=True, nullable=False, index=True) # MN-LAB-XXXX
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    lab_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), nullable=False)
    test_id = db.Column(db.Integer, db.ForeignKey('lab_tests.id'), nullable=False)
    patient_name = db.Column(db.String(120), nullable=False)
    patient_phone = db.Column(db.String(20), nullable=False)
    patient_age = db.Column(db.Integer, default=30)
    patient_gender = db.Column(db.String(20), default='Not Specified')
    collection_type = db.Column(db.String(40), default='Home Collection') # Home Collection, Lab Walk-in
    collection_address = db.Column(db.Text, nullable=True)
    collection_locality = db.Column(db.String(100), default='Sevoke Road')
    booking_date = db.Column(db.String(20), nullable=False) # YYYY-MM-DD
    time_slot = db.Column(db.String(20), nullable=False)   # 08:00 AM
    fee = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), default='Confirmed') # Confirmed, Sample Collected, Processing, Report Ready, Cancelled
    report_file_path = db.Column(db.String(250), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    laboratory = db.relationship('Laboratory')
    test = db.relationship('LabTest')

    @property
    def badge_class(self):
        s = (self.status or '').lower()
        if 'report' in s or 'ready' in s:
            return 'bg-success text-white'
        elif 'collect' in s or 'process' in s:
            return 'bg-info text-dark'
        elif 'confirm' in s:
            return 'bg-primary text-white'
        elif 'cancel' in s:
            return 'bg-danger text-white'
        return 'bg-secondary text-white'

    def to_dict(self):
        return {
            "id": self.id,
            "booking_ref": self.booking_ref,
            "lab_name": self.laboratory.name if self.laboratory else "Diagnostic Lab",
            "test_name": self.test.test_name if self.test else "Diagnostic Test",
            "patient_name": self.patient_name,
            "patient_phone": self.patient_phone,
            "collection_type": self.collection_type,
            "collection_locality": self.collection_locality,
            "booking_date": self.booking_date,
            "time_slot": self.time_slot,
            "fee": self.fee,
            "status": self.status,
            "badge_class": self.badge_class,
            "has_report": bool(self.report_file_path)
        }

# -----------------------------------------------------------------------------
# Appointment Model (Doctor Consultation Booking)
# -----------------------------------------------------------------------------
class Appointment(db.Model):
    __tablename__ = 'appointments'

    id = db.Column(db.Integer, primary_key=True)
    booking_ref = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctors.id'), nullable=False)
    patient_name = db.Column(db.String(120), nullable=False)
    patient_phone = db.Column(db.String(20), nullable=False)
    patient_email = db.Column(db.String(120), nullable=True)
    appointment_date = db.Column(db.String(20), nullable=False)  # ISO Date 'YYYY-MM-DD'
    time_slot = db.Column(db.String(20), nullable=False)        # e.g. '10:00 AM'
    mode = db.Column(db.String(60), default="In-Person Clinic Visit")
    symptoms = db.Column(db.Text, nullable=True)
    fee = db.Column(db.String(20), default="₹500")
    status = db.Column(db.String(30), default="Confirmed")      # 'Confirmed', 'Pending', 'Completed', 'Cancelled'
    cancel_reason = db.Column(db.String(150), nullable=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    consultation_session = db.relationship('ConsultationSession', backref='appointment', uselist=False, lazy=True)

    # Unique constraint ensuring no double booking for the same doctor, date and slot
    __table_args__ = (
        db.UniqueConstraint('doctor_id', 'appointment_date', 'time_slot', name='uq_doctor_date_slot'),
    )

    @hybrid_property
    def patient_id(self):
        return self.user_id

    @patient_id.setter
    def patient_id(self, val):
        self.user_id = val

    @hybrid_property
    def appointment_time(self):
        return self.time_slot

    @appointment_time.setter
    def appointment_time(self, val):
        self.time_slot = val

    @property
    def doctor_name(self):
        return self.doctor.name if self.doctor else "Medical Doctor"

    @property
    def specialty(self):
        return self.doctor.specialty if self.doctor else "General Practice"

    @property
    def clinic(self):
        return self.doctor.clinic_name if self.doctor else "Care Clinic"

    @property
    def date(self):
        return self.appointment_date

    @property
    def badge_class(self):
        status_clean = (self.status or '').lower()
        if 'confirm' in status_clean:
            return 'badge-status-confirmed'
        elif 'pend' in status_clean:
            return 'badge-status-pending'
        elif 'complete' in status_clean:
            return 'badge-status-completed'
        elif 'cancel' in status_clean:
            return 'badge-status-cancelled'
        return 'badge-status-pending'

    @property
    def can_cancel(self):
        return self.status in ['Confirmed', 'Pending', 'Pending Confirmation']

    def to_dict(self):
        return {
            "id": self.booking_ref,
            "db_id": self.id,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor_name,
            "specialty": self.specialty,
            "clinic": self.clinic,
            "patient_name": self.patient_name,
            "patient_phone": self.patient_phone,
            "date": self.appointment_date,
            "time_slot": self.time_slot,
            "mode": self.mode,
            "status": self.status,
            "badge_class": self.badge_class,
            "fee": self.fee,
            "can_cancel": self.can_cancel
        }

# -----------------------------------------------------------------------------
# Customer Notification Model (In-App Notification Center)
# -----------------------------------------------------------------------------
class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    message = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(40), default='order') # order, prescription, appointment, lab, alert
    link_url = db.Column(db.String(200), nullable=True)
    is_read = db.Column(db.Boolean, default=False, index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "message": self.message,
            "category": self.category,
            "link_url": self.link_url,
            "is_read": self.is_read,
            "created_at": self.created_at.strftime("%b %d, %I:%M %p") if self.created_at else None
        }

# -----------------------------------------------------------------------------
# Audit Log Model (Security & Sensitive Administrative Traceability)
# -----------------------------------------------------------------------------
class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(100), nullable=False) # PRESCRIPTION_REVIEW, STATUS_UPDATE, INVENTORY_CHANGE
    target_type = db.Column(db.String(60), nullable=False) # Order, Prescription, Product, User
    target_id = db.Column(db.String(60), nullable=True)
    ip_address = db.Column(db.String(60), nullable=True)
    details_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    user = db.relationship('User', foreign_keys=[user_id])

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else "System/Guest",
            "action": self.action,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "ip_address": self.ip_address,
            "details_json": self.details_json,
            "created_at": self.created_at.strftime("%b %d, %Y %I:%M %p") if self.created_at else None
        }

def log_audit_event(action: str, target_type: str, target_id=None, details=None, user_id: int = None, ip_address: str = None):
    """Utility helper to consistently record security and administrative audit logs."""
    try:
        det = json.dumps(details) if isinstance(details, (dict, list)) else str(details or '')
        entry = AuditLog(
            user_id=user_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            ip_address=ip_address,
            details_json=det,
            created_at=get_utc_now()
        )
        db.session.add(entry)
        db.session.commit()
        return entry
    except Exception:
        db.session.rollback()
        return None

# -----------------------------------------------------------------------------
# Customer Favorite Model (Persistent Saved Products & Healthcare Providers)
# -----------------------------------------------------------------------------
class Favorite(db.Model):
    __tablename__ = 'favorites'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    item_type = db.Column(db.String(30), nullable=False) # 'product', 'doctor', 'lab_test'
    item_id = db.Column(db.Integer, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'item_type', 'item_id', name='uq_user_fav_item'),
    )

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "item_type": self.item_type,
            "item_id": self.item_id,
            "created_at": self.created_at.strftime("%b %d, %Y %I:%M %p") if self.created_at else None
        }

# -----------------------------------------------------------------------------
# Customer Support & Complaints Model (Patient Grievance Redressal System)
# -----------------------------------------------------------------------------
class Complaint(db.Model):
    __tablename__ = 'complaints'

    id = db.Column(db.Integer, primary_key=True)
    ticket_number = db.Column(db.String(40), unique=True, nullable=False, index=True) # MN-TKT-2026-XXXX
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    category = db.Column(db.String(50), nullable=False) # ORDER, PRESCRIPTION, APPOINTMENT, LAB_BOOKING, SERVICE, GENERAL
    reference_id = db.Column(db.String(80), nullable=True) # Order Number, Booking Ref, etc.
    subject = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default='OPEN', index=True) # OPEN, IN_INVESTIGATION, RESOLVED, CLOSED
    admin_notes = db.Column(db.Text, nullable=True)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    resolved_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now, index=True)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('complaints', lazy=True, cascade='all, delete-orphan'))
    resolver = db.relationship('User', foreign_keys=[resolved_by_id])

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def badge_class(self):
        s = (self.status or '').upper()
        if s == 'RESOLVED':
            return 'bg-success text-white'
        elif s == 'IN_INVESTIGATION':
            return 'bg-warning text-dark'
        elif s == 'CLOSED':
            return 'bg-secondary text-white'
        return 'bg-danger text-white'

    def to_dict(self):
        return {
            "id": self.id,
            "ticket_number": self.ticket_number,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else "Customer",
            "category": self.category,
            "reference_id": self.reference_id,
            "subject": self.subject,
            "description": self.description,
            "status": self.status,
            "badge_class": self.badge_class,
            "admin_notes": self.admin_notes,
            "resolved_at": self.resolved_at.strftime("%b %d, %Y %I:%M %p") if self.resolved_at else None,
            "created_at": self.created_at.strftime("%b %d, %Y %I:%M %p") if self.created_at else None
        }

# -----------------------------------------------------------------------------

# -----------------------------------------------------------------------------
# MY HEALTH HUB: MODULE 1-5 ADVANCED HEALTHCARE ECOSYSTEM MODELS
# -----------------------------------------------------------------------------
class PatientHealthProfile(db.Model):
    __tablename__ = 'patient_health_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False, index=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), default='Not Specified')
    blood_group = db.Column(db.String(15), default='Not Specified')
    height_cm = db.Column(db.Float, nullable=True)
    weight_kg = db.Column(db.Float, nullable=True)
    allergies_json = db.Column(db.Text, default='[]')
    chronic_conditions_json = db.Column(db.Text, default='[]')
    past_surgeries = db.Column(db.Text, nullable=True)
    family_medical_history = db.Column(db.Text, nullable=True)
    current_medications = db.Column(db.Text, nullable=True)
    emergency_contact_name = db.Column(db.String(120), nullable=True)
    emergency_contact_phone = db.Column(db.String(30), nullable=True)
    emergency_contact_relation = db.Column(db.String(50), nullable=True)
    lifestyle_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def allergies_list(self):
        try:
            return json.loads(self.allergies_json or '[]')
        except Exception:
            return [a.strip() for a in str(self.allergies_json or '').split(',') if a.strip()]

    @allergies_list.setter
    def allergies_list(self, val):
        self.allergies_json = json.dumps(val if isinstance(val, (list, tuple)) else [val])

    @property
    def chronic_conditions_list(self):
        try:
            return json.loads(self.chronic_conditions_json or '[]')
        except Exception:
            return [c.strip() for c in str(self.chronic_conditions_json or '').split(',') if c.strip()]

    @chronic_conditions_list.setter
    def chronic_conditions_list(self, val):
        self.chronic_conditions_json = json.dumps(val if isinstance(val, (list, tuple)) else [val])

    @property
    def bmi(self):
        if self.height_cm and self.weight_kg and self.height_cm > 0:
            h_m = self.height_cm / 100.0
            return round(self.weight_kg / (h_m * h_m), 1)
        return None

    @property
    def bmi_category(self):
        bmi = self.bmi
        if bmi is None:
            return "N/A"
        if bmi < 18.5:
            return "Underweight"
        elif bmi < 25.0:
            return "Normal weight"
        elif bmi < 30.0:
            return "Overweight"
        return "Obese"

    @property
    def age(self):
        if self.date_of_birth:
            today = datetime.now().date()
            return today.year - self.date_of_birth.year - (
                (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day)
            )
        return None

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "age": self.age,
            "gender": self.gender,
            "blood_group": self.blood_group,
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "bmi": self.bmi,
            "bmi_category": self.bmi_category,
            "allergies": self.allergies_list,
            "chronic_conditions": self.chronic_conditions_list,
            "past_surgeries": self.past_surgeries,
            "family_medical_history": self.family_medical_history,
            "current_medications": self.current_medications,
            "emergency_contact_name": self.emergency_contact_name,
            "emergency_contact_phone": self.emergency_contact_phone,
            "emergency_contact_relation": self.emergency_contact_relation,
            "lifestyle_notes": self.lifestyle_notes,
            "updated_at": self.updated_at.strftime("%b %d, %Y") if self.updated_at else None
        }


class FamilyMember(db.Model):
    __tablename__ = 'family_members'

    id = db.Column(db.Integer, primary_key=True)
    primary_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    relationship = db.Column(db.String(50), nullable=False)
    gender = db.Column(db.String(20), default='Not Specified')
    date_of_birth = db.Column(db.Date, nullable=True)
    blood_group = db.Column(db.String(15), default='Not Specified')
    allergies_json = db.Column(db.Text, default='[]')
    chronic_conditions_json = db.Column(db.Text, default='[]')
    emergency_phone = db.Column(db.String(30), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    permissions = db.relationship('FamilyAccessPermission', backref='family_member', lazy=True, cascade='all, delete-orphan')
    medical_reports = db.relationship('MedicalReport', backref='family_member', lazy=True)
    medicine_schedules = db.relationship('MedicineSchedule', backref='family_member', lazy=True)
    appointments = db.relationship('Appointment', backref=db.backref('family_member', lazy=True), lazy=True)
    scanned_prescriptions = db.relationship('ScannedPrescription', backref='family_member', lazy=True)
    timeline_events = db.relationship('HealthTimelineEvent', backref='family_member', lazy=True)
    health_measurements = db.relationship('HealthMeasurement', backref='family_member', lazy=True)

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def allergies_list(self):
        try:
            return json.loads(self.allergies_json or '[]')
        except Exception:
            return [a.strip() for a in str(self.allergies_json or '').split(',') if a.strip()]

    @allergies_list.setter
    def allergies_list(self, val):
        self.allergies_json = json.dumps(val if isinstance(val, (list, tuple)) else [val])

    @property
    def chronic_conditions_list(self):
        try:
            return json.loads(self.chronic_conditions_json or '[]')
        except Exception:
            return [c.strip() for c in str(self.chronic_conditions_json or '').split(',') if c.strip()]

    @chronic_conditions_list.setter
    def chronic_conditions_list(self, val):
        self.chronic_conditions_json = json.dumps(val if isinstance(val, (list, tuple)) else [val])

    @property
    def age(self):
        if self.date_of_birth:
            today = datetime.now().date()
            return today.year - self.date_of_birth.year - (
                (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day)
            )
        return None

    def to_dict(self):
        return {
            "id": self.id,
            "primary_user_id": self.primary_user_id,
            "name": self.name,
            "relationship": self.relationship,
            "gender": self.gender,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "age": self.age,
            "blood_group": self.blood_group,
            "allergies": self.allergies_list,
            "chronic_conditions": self.chronic_conditions_list,
            "emergency_phone": self.emergency_phone,
            "notes": self.notes,
            "reports_count": len(self.medical_reports) if self.medical_reports else 0,
            "prescriptions_count": sum(1 for m in self.medicine_schedules if m.prescription_id) if self.medicine_schedules else 0,
            "active_schedules_count": sum(1 for m in self.medicine_schedules if m.is_active) if self.medicine_schedules else 0,
            "created_at": self.created_at.strftime("%b %d, %Y") if self.created_at else None
        }


class FamilyAccessPermission(db.Model):
    __tablename__ = 'family_access_permissions'

    id = db.Column(db.Integer, primary_key=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='CASCADE'), nullable=False, index=True)
    granted_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    can_view_records = db.Column(db.Boolean, default=True)
    can_upload_reports = db.Column(db.Boolean, default=True)
    can_book_appointments = db.Column(db.Boolean, default=True)
    can_manage_medicines = db.Column(db.Boolean, default=True)
    consent_status = db.Column(db.String(30), default='ACTIVE')
    consent_notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id": self.id,
            "family_member_id": self.family_member_id,
            "granted_by_user_id": self.granted_by_user_id,
            "can_view_records": self.can_view_records,
            "can_upload_reports": self.can_upload_reports,
            "can_book_appointments": self.can_book_appointments,
            "can_manage_medicines": self.can_manage_medicines,
            "consent_status": self.consent_status,
            "consent_notes": self.consent_notes,
            "updated_at": self.updated_at.strftime("%b %d, %Y") if self.updated_at else None
        }


class MedicalReport(db.Model):
    __tablename__ = 'medical_reports'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True, index=True)
    report_title = db.Column(db.String(200), nullable=False)
    report_type = db.Column(db.String(80), default='Blood Test')
    report_date = db.Column(db.Date, nullable=True)
    laboratory_name = db.Column(db.String(150), default='Diagnostic Laboratory')
    file_path = db.Column(db.String(300), nullable=False)
    file_name = db.Column(db.String(200), nullable=False)
    file_type = db.Column(db.String(20), nullable=False)
    file_size_bytes = db.Column(db.Integer, default=0)
    extracted_text = db.Column(db.Text, nullable=True)
    ai_summary = db.Column(db.Text, nullable=True)
    ai_interpretation = db.Column(db.Text, nullable=True)
    abnormal_count = db.Column(db.Integer, default=0)
    total_tests_count = db.Column(db.Integer, default=0)
    ocr_engine_used = db.Column(db.String(50), default='PyMuPDF+Tesseract')
    status = db.Column(db.String(30), default='PROCESSED', index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    results = db.relationship('MedicalReportResult', backref='report', lazy=True, cascade='all, delete-orphan', order_by='MedicalReportResult.id')

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def target_patient_name(self):
        if self.family_member:
            return f"{self.family_member.name} ({self.family_member.relationship})"
        return self.user.name if self.user else "Patient"

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "patient_name": self.target_patient_name,
            "report_title": self.report_title,
            "report_type": self.report_type,
            "report_date": self.report_date.isoformat() if self.report_date else None,
            "laboratory_name": self.laboratory_name,
            "file_name": self.file_name,
            "file_type": self.file_type,
            "file_size_kb": round(self.file_size_bytes / 1024.0, 1) if self.file_size_bytes else 0,
            "ai_summary": self.ai_summary,
            "ai_interpretation": self.ai_interpretation,
            "abnormal_count": self.abnormal_count,
            "total_tests_count": self.total_tests_count,
            "status": self.status,
            "ocr_engine": self.ocr_engine_used,
            "extracted_text_preview": (self.extracted_text or "")[:1500],
            "created_at": self.created_at.strftime("%b %d, %Y %I:%M %p") if self.created_at else None,
            "results": [r.to_dict() for r in self.results] if self.results else []
        }


class MedicalReportResult(db.Model):
    __tablename__ = 'medical_report_results'

    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey('medical_reports.id', ondelete='CASCADE'), nullable=False, index=True)
    test_name = db.Column(db.String(150), nullable=False)
    test_category = db.Column(db.String(80), default='General')
    measured_value = db.Column(db.Float, nullable=True)
    value_text = db.Column(db.String(80), nullable=False)
    unit = db.Column(db.String(50), nullable=True)
    reference_min = db.Column(db.Float, nullable=True)
    reference_max = db.Column(db.Float, nullable=True)
    reference_text = db.Column(db.String(100), nullable=True)
    status = db.Column(db.String(30), default='NORMAL', index=True)
    terminology_explanation = db.Column(db.Text, nullable=True)
    clinical_note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id": self.id,
            "report_id": self.report_id,
            "test_name": self.test_name,
            "test_category": self.test_category,
            "measured_value": self.measured_value,
            "value_text": self.value_text,
            "unit": self.unit,
            "reference_min": self.reference_min,
            "reference_max": self.reference_max,
            "reference_text": self.reference_text,
            "status": self.status,
            "terminology_explanation": self.terminology_explanation,
            "clinical_note": self.clinical_note
        }


class MedicineSchedule(db.Model):
    __tablename__ = 'medicine_schedules'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True, index=True)
    prescription_id = db.Column(db.Integer, db.ForeignKey('prescriptions.id', ondelete='SET NULL'), nullable=True)
    medicine_name = db.Column(db.String(150), nullable=False)
    dosage = db.Column(db.String(100), default='1 Tablet')
    instructions = db.Column(db.String(250), default='Take after meals')
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    schedule_morning = db.Column(db.Boolean, default=True)
    morning_time = db.Column(db.String(10), default='08:00')
    schedule_afternoon = db.Column(db.Boolean, default=False)
    afternoon_time = db.Column(db.String(10), default='13:00')
    schedule_night = db.Column(db.Boolean, default=True)
    night_time = db.Column(db.String(10), default='20:30')
    total_quantity = db.Column(db.Integer, default=30)
    remaining_quantity = db.Column(db.Integer, default=30)
    refill_threshold = db.Column(db.Integer, default=5)
    refill_reminder_sent = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    dose_logs = db.relationship('MedicineDoseLog', backref='schedule', lazy=True, cascade='all, delete-orphan', order_by='MedicineDoseLog.dose_date.desc(), MedicineDoseLog.id.desc()')

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def daily_frequency(self):
        count = 0
        if self.schedule_morning:
            count += 1
        if self.schedule_afternoon:
            count += 1
        if self.schedule_night:
            count += 1
        return count

    @property
    def target_patient_name(self):
        if self.family_member:
            return f"{self.family_member.name} ({self.family_member.relationship})"
        return self.user.name if self.user else "Patient"

    @property
    def is_refill_needed(self):
        return (self.remaining_quantity or 0) <= (self.refill_threshold or 5)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "patient_name": self.target_patient_name,
            "prescription_id": self.prescription_id,
            "medicine_name": self.medicine_name,
            "dosage": self.dosage,
            "instructions": self.instructions,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "schedule_morning": self.schedule_morning,
            "morning_time": self.morning_time,
            "schedule_afternoon": self.schedule_afternoon,
            "afternoon_time": self.afternoon_time,
            "schedule_night": self.schedule_night,
            "night_time": self.night_time,
            "daily_frequency": self.daily_frequency,
            "total_quantity": self.total_quantity,
            "remaining_quantity": self.remaining_quantity,
            "refill_threshold": self.refill_threshold,
            "is_refill_needed": self.is_refill_needed,
            "is_active": self.is_active,
            "created_at": self.created_at.strftime("%b %d, %Y") if self.created_at else None
        }


class MedicineDoseLog(db.Model):
    __tablename__ = 'medicine_dose_logs'

    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey('medicine_schedules.id', ondelete='CASCADE'), nullable=False, index=True)
    dose_date = db.Column(db.Date, nullable=False, index=True)
    time_of_day = db.Column(db.String(20), nullable=False)
    scheduled_time = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), default='PENDING', index=True)
    taken_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.String(250), nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    __table_args__ = (
        db.UniqueConstraint('schedule_id', 'dose_date', 'time_of_day', name='uq_sched_date_slot'),
    )

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id": self.id,
            "schedule_id": self.schedule_id,
            "medicine_name": self.schedule.medicine_name if self.schedule else None,
            "dosage": self.schedule.dosage if self.schedule else None,
            "dose_date": self.dose_date.isoformat() if self.dose_date else None,
            "time_of_day": self.time_of_day,
            "scheduled_time": self.scheduled_time,
            "status": self.status,
            "taken_at": self.taken_at.strftime("%I:%M %p") if self.taken_at else None,
            "notes": self.notes
        }


class ConsultationSession(db.Model):
    __tablename__ = 'consultation_sessions'

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.String(64), unique=True, nullable=False, index=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey('appointments.id', ondelete='SET NULL'), nullable=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctors.id'), nullable=False, index=True)
    patient_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True)
    title = db.Column(db.String(200), default='Online Medical Video Consultation')
    scheduled_time = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(30), default='SCHEDULED', index=True)
    started_at = db.Column(db.DateTime, nullable=True)
    ended_at = db.Column(db.DateTime, nullable=True)
    consultation_notes = db.Column(db.Text, nullable=True)
    digital_prescription_text = db.Column(db.Text, nullable=True)
    digital_prescription_file = db.Column(db.String(250), nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    family_member = db.relationship('FamilyMember', foreign_keys=[family_member_id], lazy=True)
    participants = db.relationship('ConsultationParticipant', backref='session', lazy=True, cascade='all, delete-orphan')

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def duration_minutes(self):
        if self.started_at and self.ended_at:
            delta = self.ended_at - self.started_at
            return max(1, int(delta.total_seconds() / 60))
        return None

    @property
    def patient_display_name(self):
        if self.family_member_id and self.family_member:
            return f"{self.family_member.name} ({self.family_member.relationship})"
        return self.patient_user.name if self.patient_user else "Patient"

    def to_dict(self):
        return {
            "id": self.id,
            "room_id": self.room_id,
            "appointment_id": self.appointment_id,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor.name if self.doctor else "Doctor",
            "doctor_specialty": self.doctor.specialty if self.doctor else "General",
            "doctor_avatar": self.doctor.avatar if self.doctor else "/static/images/doctor-placeholder.svg",
            "patient_user_id": self.patient_user_id,
            "patient_name": self.patient_display_name,
            "family_member_id": self.family_member_id,
            "title": self.title,
            "scheduled_time": self.scheduled_time.strftime("%b %d, %Y %I:%M %p") if self.scheduled_time else None,
            "status": self.status,
            "started_at": self.started_at.strftime("%I:%M %p") if self.started_at else None,
            "ended_at": self.ended_at.strftime("%I:%M %p") if self.ended_at else None,
            "duration_minutes": self.duration_minutes,
            "consultation_notes": self.consultation_notes,
            "has_prescription": bool(self.digital_prescription_text or self.digital_prescription_file),
            "digital_prescription_text": self.digital_prescription_text,
            "created_at": self.created_at.strftime("%b %d, %Y") if self.created_at else None
        }


class ConsultationParticipant(db.Model):
    __tablename__ = 'consultation_participants'

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('consultation_sessions.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    role = db.Column(db.String(30), nullable=False)
    socket_id = db.Column(db.String(128), nullable=True)
    joined_at = db.Column(db.DateTime, default=get_utc_now)
    left_at = db.Column(db.DateTime, nullable=True)
    media_state = db.Column(db.String(60), default='audio_video_active')

    user = db.relationship('User', foreign_keys=[user_id])

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def to_dict(self):
        return {
            "id": self.id,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else "User",
            "role": self.role,
            "socket_id": self.socket_id,
            "joined_at": self.joined_at.strftime("%I:%M:%S %p") if self.joined_at else None,
            "left_at": self.left_at.strftime("%I:%M:%S %p") if self.left_at else None,
            "media_state": self.media_state
        }


class HealthChatHistory(db.Model):
    __tablename__ = 'health_chat_history'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True, index=True)
    session_id = db.Column(db.String(64), default='default', index=True)
    sender = db.Column(db.String(10), nullable=False)
    message = db.Column(db.Text, nullable=False)
    language = db.Column(db.String(10), default='en')
    context_metadata_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)


    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def context_metadata(self):
        try:
            return json.loads(self.context_metadata_json or '{}')
        except Exception:
            return {}

    @context_metadata.setter
    def context_metadata(self, val):
        self.context_metadata_json = json.dumps(val if isinstance(val, dict) else {})

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "session_id": self.session_id,
            "sender": self.sender,
            "message": self.message,
            "language": self.language,
            "metadata": self.context_metadata,
            "created_at": self.created_at.strftime("%I:%M %p") if self.created_at else None
        }



# -----------------------------------------------------------------------------
# MediNear AI 2.0: Scanned Prescription & Medicine Extraction Models
# -----------------------------------------------------------------------------
class ScannedPrescription(db.Model):
    """Stores OCR-scanned prescription documents and clinical metadata."""
    __tablename__ = 'scanned_prescriptions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True, index=True)
    filename = db.Column(db.String(250), nullable=False)
    original_filename = db.Column(db.String(250), nullable=False)
    file_type = db.Column(db.String(20), default="image")  # image or pdf
    raw_extracted_text = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(40), default="EXTRACTED")  # UPLOADED, EXTRACTED, CONFIRMED, SYNCED_TO_REMINDER
    doctor_detected = db.Column(db.String(150), nullable=True)
    clinic_detected = db.Column(db.String(200), nullable=True)
    date_detected = db.Column(db.String(50), nullable=True)
    confidence_score = db.Column(db.Float, default=0.88)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    medicines = db.relationship('ScannedMedicineItem', backref='prescription', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "family_member_name": self.family_member.name if self.family_member else None,
            "filename": self.filename,
            "original_filename": self.original_filename,
            "file_type": self.file_type,
            "status": self.status,
            "doctor_detected": self.doctor_detected,
            "clinic_detected": self.clinic_detected,
            "date_detected": self.date_detected,
            "confidence_score": round(self.confidence_score or 0.85, 2),
            "notes": self.notes,
            "medicines": [m.to_dict() for m in self.medicines],
            "created_at": self.created_at.strftime("%Y-%m-%d %I:%M %p") if self.created_at else None
        }


class ScannedMedicineItem(db.Model):
    """Structured medicine items extracted from an OCR-scanned prescription."""
    __tablename__ = 'scanned_medicine_items'

    id = db.Column(db.Integer, primary_key=True)
    scanned_prescription_id = db.Column(db.Integer, db.ForeignKey('scanned_prescriptions.id', ondelete='CASCADE'), nullable=False, index=True)
    medicine_name = db.Column(db.String(150), nullable=False)
    strength = db.Column(db.String(60), nullable=True)
    form = db.Column(db.String(50), default="Tablet")  # Tablet, Capsule, Syrup, Drops, Ointment, Injection
    dosage = db.Column(db.String(80), default="")
    frequency = db.Column(db.String(100), default="")
    timing = db.Column(db.String(120), default="")
    morning = db.Column(db.Boolean, default=False)
    afternoon = db.Column(db.Boolean, default=False)
    night = db.Column(db.Boolean, default=False)
    duration_days = db.Column(db.Integer, nullable=True)
    instructions = db.Column(db.String(250), default="")
    is_confirmed = db.Column(db.Boolean, default=False)
    is_uncertain = db.Column(db.Boolean, default=False)
    synced_to_reminder = db.Column(db.Boolean, default=False)
    confidence = db.Column(db.Float, default=0.9)

    def to_dict(self):
        return {
            "id": self.id,
            "scanned_prescription_id": self.scanned_prescription_id,
            "medicine_name": self.medicine_name,
            "strength": self.strength or "",
            "form": self.form,
            "dosage": self.dosage or "",
            "frequency": self.frequency or "",
            "timing": self.timing or "",
            "morning": self.morning,
            "afternoon": self.afternoon,
            "night": self.night,
            "duration_days": self.duration_days,
            "instructions": self.instructions or "",
            "is_confirmed": self.is_confirmed,
            "is_uncertain": bool(self.is_uncertain or (self.confidence is not None and self.confidence < 0.78)),
            "synced_to_reminder": self.synced_to_reminder,
            "confidence": round(self.confidence or 0.85, 2)
        }


# -----------------------------------------------------------------------------
# MediNear AI 2.0: Smart Health Timeline & Vitals Logging
# -----------------------------------------------------------------------------
class HealthTimelineEvent(db.Model):
    """Unified chronological health history event for patient records."""
    __tablename__ = 'health_timeline_events'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True, index=True)
    event_type = db.Column(db.String(50), nullable=False)  # REPORT, PRESCRIPTION, APPOINTMENT, MEDICINE, VITAL, SYMPTOM, SOS, NOTE
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    event_date = db.Column(db.DateTime, default=get_utc_now, index=True)
    severity = db.Column(db.String(20), default="NORMAL")  # NORMAL, ATTENTION, CRITICAL, SUCCESS
    metadata_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    def to_dict(self):
        meta = {}
        if self.metadata_json:
            try:
                meta = json.loads(self.metadata_json)
            except Exception:
                meta = {}
        return {
            "id": self.id,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "family_member_name": self.family_member.name if self.family_member else None,
            "event_type": self.event_type,
            "title": self.title,
            "description": self.description,
            "event_date": self.event_date.strftime("%Y-%m-%d %I:%M %p") if self.event_date else None,
            "date_iso": self.event_date.isoformat() if self.event_date else None,
            "severity": self.severity,
            "metadata": meta,
            "created_at": self.created_at.strftime("%Y-%m-%d") if self.created_at else None
        }


class HealthMeasurement(db.Model):
    """Numeric vital signs and health measurements with reference classification."""
    __tablename__ = 'health_measurements'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    family_member_id = db.Column(db.Integer, db.ForeignKey('family_members.id', ondelete='SET NULL'), nullable=True, index=True)
    parameter_name = db.Column(db.String(100), nullable=False)  # e.g., Blood Pressure Systolic, Fasting Glucose, SpO2
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(40), nullable=False)
    reference_low = db.Column(db.Float, nullable=True)
    reference_high = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(20), default="NORMAL")  # NORMAL, HIGH, LOW, CRITICAL
    recorded_at = db.Column(db.DateTime, default=get_utc_now, index=True)
    notes = db.Column(db.String(250), nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "family_member_id": self.family_member_id,
            "family_member_name": self.family_member.name if self.family_member else None,
            "parameter_name": self.parameter_name,
            "value": self.value,
            "unit": self.unit,
            "reference_low": self.reference_low,
            "reference_high": self.reference_high,
            "status": self.status,
            "recorded_at": self.recorded_at.strftime("%Y-%m-%d %I:%M %p") if self.recorded_at else None,
            "date_iso": self.recorded_at.isoformat() if self.recorded_at else None,
            "notes": self.notes
        }


# -----------------------------------------------------------------------------
# MediNear AI 2.0: Preventive Health & Wellness Models
# -----------------------------------------------------------------------------
class WellnessDailyLog(db.Model):
    """Daily preventative health tracking: hydration, sleep, activity & transparent score."""
    __tablename__ = 'wellness_daily_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    log_date = db.Column(db.Date, nullable=False, default=lambda: get_utc_now().date(), index=True)
    water_intake_ml = db.Column(db.Integer, default=0)       # Target: 2500 ml
    sleep_hours = db.Column(db.Float, default=7.0)           # Target: 7-9 hrs
    activity_minutes = db.Column(db.Integer, default=30)     # Target: 30-60 mins
    steps_count = db.Column(db.Integer, default=0)           # Target: 8000 steps
    mood = db.Column(db.String(30), default="Good")          # Great, Good, Neutral, Tired, Stressed
    wellness_score = db.Column(db.Integer, default=75)       # 0 - 100
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    @property
    def water_ml(self):
        return self.water_intake_ml

    @water_ml.setter
    def water_ml(self, val):
        self.water_intake_ml = val

    def calculate_wellness_score(self, adherence_pct=100.0):
        total = self.calculate_score(adherence_pct)
        cat = "Excellent" if total >= 80 else "Good" if total >= 60 else "Needs Attention"
        cat_class = "success" if total >= 80 else "primary" if total >= 60 else "warning"
        tip = (
            "Outstanding habits! You are meeting optimal hydration, sleep, and activity benchmarks."
            if total >= 80 else
            "Great progress! Try to increase your water intake and complete 30+ minutes of brisk walking."
            if total >= 60 else
            "Focus on sleeping at least 7 hours and logging your daily prescribed medications on time."
        )
        return {
            "overall_score": total,
            "category": cat,
            "category_class": cat_class,
            "dynamic_tip": tip,
            "breakdown": {
                "hydration": min(25, int((self.water_intake_ml / 2500.0) * 25)),
                "sleep": 25 if 7.0 <= self.sleep_hours <= 9.0 else 18,
                "activity": min(25, int((self.activity_minutes / 45.0) * 25)),
                "medication_adherence": int((adherence_pct / 100.0) * 25)
            }
        }

    def calculate_score(self, adherence_pct=100.0):
        """
        Calculates an explainable 0-100 wellness score:
        - Water (25 pts): 2500ml target
        - Sleep (25 pts): 7-9 hours optimal
        - Activity (25 pts): 45 mins target
        - Medicine Adherence (25 pts): based on daily dose completion
        """
        water_score = min(25, int((self.water_intake_ml / 2500.0) * 25))

        if 7.0 <= self.sleep_hours <= 9.0:
            sleep_score = 25
        elif 6.0 <= self.sleep_hours < 7.0 or 9.0 < self.sleep_hours <= 10.0:
            sleep_score = 18
        elif self.sleep_hours >= 5.0:
            sleep_score = 12
        else:
            sleep_score = 6

        act_score = min(25, int((self.activity_minutes / 45.0) * 25))
        med_score = int((adherence_pct / 100.0) * 25)

        total = max(0, min(100, water_score + sleep_score + act_score + med_score))
        self.wellness_score = total
        return total

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "log_date": self.log_date.strftime("%Y-%m-%d") if self.log_date else None,
            "water_intake_ml": self.water_intake_ml,
            "water_goal_ml": 2500,
            "water_pct": min(100, int((self.water_intake_ml / 2500.0) * 100)),
            "sleep_hours": self.sleep_hours,
            "activity_minutes": self.activity_minutes,
            "steps_count": self.steps_count,
            "mood": self.mood,
            "wellness_score": self.wellness_score,
            "notes": self.notes
        }


class PreventiveScreening(db.Model):
    """Personalized preventive checkup & screening milestones."""
    __tablename__ = 'preventive_screenings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    screening_name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(80), default="General Checkup")
    frequency_months = db.Column(db.Integer, default=12)
    last_completed = db.Column(db.Date, nullable=True)
    next_due = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(30), default="PENDING")  # PENDING, COMPLETED, OVERDUE
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)

    def to_dict(self):
        today = datetime.now().date()
        is_overdue = self.next_due < today if self.next_due else False
        return {
            "id": self.id,
            "user_id": self.user_id,
            "screening_name": self.screening_name,
            "category": self.category,
            "frequency_months": self.frequency_months,
            "last_completed": self.last_completed.strftime("%Y-%m-%d") if self.last_completed else None,
            "next_due": self.next_due.strftime("%Y-%m-%d") if self.next_due else None,
            "status": "OVERDUE" if is_overdue and self.status != "COMPLETED" else self.status,
            "notes": self.notes
        }


# -----------------------------------------------------------------------------
# MediNear AI 2.0: Safety-First Emergency SOS Logs
# -----------------------------------------------------------------------------
class EmergencySOSLog(db.Model):
    """Safety-critical emergency SOS trigger audit and medical card snapshot."""
    __tablename__ = 'emergency_sos_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    resolved_locality = db.Column(db.String(150), default="Siliguri, West Bengal")
    emergency_type = db.Column(db.String(80), default="Acute Medical Emergency")
    is_simulation = db.Column(db.Boolean, default=True)  # Clearly labels hackathon/testing simulation
    contacts_notified_json = db.Column(db.Text, nullable=True)
    hospitals_suggested_json = db.Column(db.Text, nullable=True)
    medical_snapshot_json = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(40), default="TRIGGERED")
    triggered_at = db.Column(db.DateTime, default=get_utc_now)

    def to_dict(self):
        contacts = []
        if self.contacts_notified_json:
            try:
                contacts = json.loads(self.contacts_notified_json)
            except Exception:
                contacts = []
        hospitals = []
        if self.hospitals_suggested_json:
            try:
                hospitals = json.loads(self.hospitals_suggested_json)
            except Exception:
                hospitals = []
        snapshot = {}
        if self.medical_snapshot_json:
            try:
                snapshot = json.loads(self.medical_snapshot_json)
            except Exception:
                snapshot = {}
        return {
            "id": self.id,
            "user_id": self.user_id,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "resolved_locality": self.resolved_locality,
            "emergency_type": self.emergency_type,
            "is_simulation": self.is_simulation,
            "contacts_notified": contacts,
            "hospitals_suggested": hospitals,
            "medical_snapshot": snapshot,
            "status": self.status,
            "triggered_at": self.triggered_at.strftime("%Y-%m-%d %I:%M:%S %p") if self.triggered_at else None
        }

class EmergencyContact(db.Model):
    """Patient-managed emergency contacts for Emergency SOS Mode."""
    __tablename__ = 'emergency_contacts'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    relationship = db.Column(db.String(60), default="Family")
    is_primary = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "name": self.name,
            "phone": self.phone,
            "relationship": self.relationship,
            "is_primary": self.is_primary,
            "created_at": self.created_at.strftime("%Y-%m-%d %I:%M %p") if self.created_at else None
        }


# -----------------------------------------------------------------------------
# Patient Notification Preferences, Events, Message Logs & Templates
# -----------------------------------------------------------------------------
class NotificationPreference(db.Model):
    __tablename__ = 'notification_preferences'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False, index=True)
    whatsapp_enabled = db.Column(db.Boolean, default=True, nullable=False)
    sms_enabled = db.Column(db.Boolean, default=True, nullable=False)
    email_enabled = db.Column(db.Boolean, default=True, nullable=False)
    in_app_enabled = db.Column(db.Boolean, default=True, nullable=False)
    sms_fallback_enabled = db.Column(db.Boolean, default=True, nullable=False)
    appointment_reminders = db.Column(db.Boolean, default=True, nullable=False)
    medicine_reminders = db.Column(db.Boolean, default=True, nullable=False)
    order_updates = db.Column(db.Boolean, default=True, nullable=False)
    report_updates = db.Column(db.Boolean, default=True, nullable=False)
    verified_phone = db.Column(db.String(20), nullable=True)
    verified_email = db.Column(db.String(150), nullable=True)
    consent_given = db.Column(db.Boolean, default=False, nullable=False)
    consent_source = db.Column(db.String(60), default='unset')
    consent_timestamp = db.Column(db.DateTime, nullable=True)
    opted_out_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    user = db.relationship('User', foreign_keys=[user_id])

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "whatsapp_enabled": self.whatsapp_enabled,
            "sms_enabled": self.sms_enabled,
            "email_enabled": self.email_enabled,
            "in_app_enabled": self.in_app_enabled,
            "sms_fallback_enabled": self.sms_fallback_enabled,
            "appointment_reminders": self.appointment_reminders,
            "medicine_reminders": self.medicine_reminders,
            "order_updates": self.order_updates,
            "report_updates": self.report_updates,
            "verified_phone": self.verified_phone,
            "verified_email": self.verified_email,
            "consent_given": self.consent_given,
            "consent_source": self.consent_source,
            "consent_timestamp": self.consent_timestamp.isoformat() if self.consent_timestamp else None,
            "opted_out_at": self.opted_out_at.isoformat() if self.opted_out_at else None,
            "updated_at": self.updated_at.strftime("%Y-%m-%d %I:%M %p") if self.updated_at else None,
        }


class NotificationEvent(db.Model):
    __tablename__ = 'notification_events'

    id = db.Column(db.Integer, primary_key=True)
    event_key = db.Column(db.String(160), unique=True, nullable=False, index=True)
    event_type = db.Column(db.String(80), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    entity_type = db.Column(db.String(60), nullable=True)
    entity_id = db.Column(db.String(80), nullable=True)
    payload_summary_json = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), default='QUEUED', index=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    processed_at = db.Column(db.DateTime, nullable=True)

    logs = db.relationship('MessageLog', backref='event', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            "id": self.id,
            "event_key": self.event_key,
            "event_type": self.event_type,
            "user_id": self.user_id,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "status": self.status,
            "created_at": self.created_at.strftime("%d %b %Y, %I:%M %p") if self.created_at else None,
            "processed_at": self.processed_at.strftime("%d %b %Y, %I:%M %p") if self.processed_at else None,
        }


class MessageLog(db.Model):
    __tablename__ = 'message_logs'

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('notification_events.id', ondelete='CASCADE'), nullable=True, index=True)
    event_key = db.Column(db.String(160), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True, index=True)
    event_type = db.Column(db.String(80), nullable=False, index=True)
    channel = db.Column(db.String(30), nullable=False, index=True)  # WHATSAPP, SMS, IN_APP
    provider = db.Column(db.String(40), nullable=True)
    recipient = db.Column(db.String(60), nullable=True)
    template_name = db.Column(db.String(100), nullable=True)
    message_preview = db.Column(db.String(280), nullable=True)
    delivery_status = db.Column(db.String(30), default='QUEUED', index=True)  # QUEUED, SENT, DELIVERED, FAILED, RETRY_SCHEDULED, SKIPPED
    provider_message_id = db.Column(db.String(120), nullable=True, index=True)
    retry_count = db.Column(db.Integer, default=0)
    max_retries = db.Column(db.Integer, default=3)
    error_details = db.Column(db.Text, nullable=True)
    consent_reference = db.Column(db.String(80), nullable=True)
    created_at = db.Column(db.DateTime, default=get_utc_now)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    user = db.relationship('User', foreign_keys=[user_id])

    def to_dict(self):
        return {
            "id": self.id,
            "event_id": self.event_id,
            "event_key": self.event_key,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else None,
            "event_type": self.event_type,
            "channel": self.channel,
            "provider": self.provider,
            "recipient": self.recipient,
            "template_name": self.template_name,
            "message_preview": self.message_preview,
            "delivery_status": self.delivery_status,
            "provider_message_id": self.provider_message_id,
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "error_details": self.error_details,
            "consent_reference": self.consent_reference,
            "created_at": self.created_at.strftime("%d %b %Y, %I:%M %p") if self.created_at else None,
            "updated_at": self.updated_at.strftime("%d %b %Y, %I:%M %p") if self.updated_at else None,
        }


class NotificationTemplate(db.Model):
    __tablename__ = 'notification_templates'

    id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(80), unique=True, nullable=False, index=True)
    category = db.Column(db.String(40), default='general')
    whatsapp_template_name = db.Column(db.String(100), nullable=False)
    sms_template_text = db.Column(db.String(320), nullable=False)
    title_template = db.Column(db.String(120), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=get_utc_now, onupdate=get_utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "event_type": self.event_type,
            "category": self.category,
            "whatsapp_template_name": self.whatsapp_template_name,
            "sms_template_text": self.sms_template_text,
            "title_template": self.title_template,
            "is_active": self.is_active,
            "updated_at": self.updated_at.strftime("%Y-%m-%d %I:%M %p") if self.updated_at else None,
        }


# -----------------------------------------------------------------------------
# Database Schema Auto-Migration
# -----------------------------------------------------------------------------
def ensure_schema_migrations(database: SQLAlchemy):
    """Safely updates SQLite & PostgreSQL tables with missing columns across versions and creates new tables."""
    from sqlalchemy import inspect
    try:
        database.create_all()
    except Exception:
        pass
    is_sqlite = "sqlite" in str(database.engine.url).lower()
    bool_true = "1" if is_sqlite else "TRUE"
    bool_false = "0" if is_sqlite else "FALSE"
    dt_type = "DATETIME" if is_sqlite else "TIMESTAMP"

    insp = inspect(database.engine)
    with database.engine.connect() as conn:
        migrations = [
            ('doctors', 'locality', "VARCHAR(100) DEFAULT 'Sevoke Road'"),
            ('doctors', 'is_sample_data', f"BOOLEAN DEFAULT {bool_true}"),
            ('hospitals', 'locality', "VARCHAR(100) DEFAULT 'Sevoke Road'"),
            ('hospitals', 'is_sample_data', f"BOOLEAN DEFAULT {bool_true}"),
            ('pharmacies', 'locality', "VARCHAR(100) DEFAULT 'Sevoke Road'"),
            ('pharmacies', 'last_updated_stock', dt_type),
            ('pharmacies', 'is_sample_data', f"BOOLEAN DEFAULT {bool_true}"),
            ('pharmacies', 'license_number', "VARCHAR(80) DEFAULT 'WB-SLG-PH-2026-001'"),
            ('pharmacies', 'opening_time', "VARCHAR(20) DEFAULT '08:00 AM'"),
            ('pharmacies', 'closing_time', "VARCHAR(20) DEFAULT '11:00 PM'"),
            ('pharmacies', 'is_active', f"BOOLEAN DEFAULT {bool_true}"),
            ('pharmacies', 'rating', "FLOAT DEFAULT 4.6"),
            ('pharmacies', 'reviews_count', "INTEGER DEFAULT 50"),
            ('users', 'pharmacy_id', "INTEGER REFERENCES pharmacies(id)"),
            ('users', 'doctor_id', "INTEGER REFERENCES doctors(id)"),
            ('users', 'failed_login_attempts', "INTEGER DEFAULT 0"),
            ('users', 'locked_until', dt_type),
            ('appointments', 'family_member_id', "INTEGER REFERENCES family_members(id)"),
            ('prescriptions', 'family_member_id', "INTEGER REFERENCES family_members(id)"),
            ('orders', 'inventory_reserved', f"BOOLEAN DEFAULT {bool_true}"),
            ('orders', 'cart_signature', "VARCHAR(120)"),
            ('payments', 'razorpay_order_id', "VARCHAR(80)"),
            ('payments', 'razorpay_payment_id', "VARCHAR(80)"),
            ('payments', 'razorpay_signature', "VARCHAR(160)"),
            ('payments', 'receipt', "VARCHAR(80)"),
            ('payments', 'failure_reason', "TEXT"),
            ('scanned_medicine_items', 'strength', "VARCHAR(60)"),
            ('scanned_medicine_items', 'is_uncertain', f"BOOLEAN DEFAULT {bool_false}"),
            ('notification_preferences', 'email_enabled', f"BOOLEAN DEFAULT {bool_true}"),
            ('notification_preferences', 'verified_email', "VARCHAR(150)"),
        ]
        existing_cache = {}
        for table, col, col_def in migrations:
            try:
                if table not in existing_cache:
                    if not insp.has_table(table):
                        existing_cache[table] = set()
                    else:
                        existing_cache[table] = {c["name"] for c in insp.get_columns(table)}
                if existing_cache[table] and col not in existing_cache[table]:
                    conn.execute(database.text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                    conn.commit()
                    existing_cache[table].add(col)
            except Exception:
                pass

# -----------------------------------------------------------------------------
# Database Seeder (Siliguri, West Bengal Location-Aware Complete Super App Dataset)
# -----------------------------------------------------------------------------
def seed_database(database: SQLAlchemy):
    """Populates realistic, verified-style Siliguri healthcare data safely."""
    ensure_schema_migrations(database)

    from sqlalchemy.exc import IntegrityError

    # 1. Seed Users (Demo Patient, Pharmacy Staff, Doctor, Delivery & Admin)
    try:
        with database.session.no_autoflush:
            patient = User.query.filter_by(email="patient@example.com").first()
            if not patient:
                patient = User(
                    name="Arun Kumar",
                    email="patient@example.com",
                    phone="9876543210",
                    role="patient",
                    blood_group="B+ (Positive)",
                    emergency_contact="+91 98320 11000 (Family)"
                )
                patient.set_password("Patient@123")
                database.session.add(patient)

            admin = User.query.filter_by(email="admin@example.com").first()
            if not admin:
                admin = User(
                    name="Dr. Suresh Verma",
                    email="admin@example.com",
                    phone="9832011223",
                    role="admin",
                    blood_group="O+ (Positive)"
                )
                admin.set_password("Admin@123")
                database.session.add(admin)

            pharm_staff = User.query.filter_by(email="pharmacy@example.com").first()
            if not pharm_staff:
                pharm_staff = User(
                    name="Rajesh Chemist",
                    email="pharmacy@example.com",
                    phone="9832044111",
                    role="pharmacy_staff",
                    blood_group="A+ (Positive)",
                    pharmacy_id=1
                )
                pharm_staff.set_password("Pharmacy@123")
                database.session.add(pharm_staff)

            doc_user = User.query.filter_by(email="doctor@example.com").first()
            if not doc_user:
                doc_user = User(
                    name="Dr. Ananya Sharma",
                    email="doctor@example.com",
                    phone="9832024890",
                    role="healthcare_provider",
                    blood_group="AB+ (Positive)",
                    doctor_id=1
                )
                doc_user.set_password("Doctor@123")
                database.session.add(doc_user)

            delivery_rider = User.query.filter_by(email="delivery@example.com").first()
            if not delivery_rider:
                delivery_rider = User(
                    name="Bikram Thapa",
                    email="delivery@example.com",
                    phone="9832054321",
                    role="delivery_operator",
                    blood_group="O+ (Positive)"
                )
                delivery_rider.set_password("Delivery@123")
                database.session.add(delivery_rider)

            database.session.commit()
    except IntegrityError:
        database.session.rollback()

    # 2. Seed Siliguri Doctors across 10 Localities
    if Doctor.query.filter_by(city="Siliguri").count() < 10:
        siliguri_doctors = [
            Doctor(
                name="Dr. Ananya Sharma",
                specialty="General Physician",
                qualifications="MBBS, MD (Internal Medicine) - NBMCH",
                experience_years=11,
                verification_status=True,
                clinic_name="CareFirst Health Clinic & Diagnostics",
                clinic_address="Suite 204, Metro Plaza, Sevoke Road (Near Panitanki More)",
                locality="Sevoke Road",
                city="Siliguri",
                latitude=26.7360,
                longitude=88.4325,
                distance_km=1.0,
                consultation_fee=500,
                rating=4.9,
                reviews_count=184,
                available_today=True,
                availability_info="Available Today: 4:30 PM - 8:00 PM",
                languages="English, Bengali, Hindi, Nepali",
                about="Dr. Ananya Sharma has over 11 years of experience in internal medicine, infectious diseases, hypertension, and preventive primary care across North Bengal.",
                phone="+91 98320 24890",
                email="dr.ananya@carefirst.example.org",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Rajesh Iyer",
                specialty="Cardiologist",
                qualifications="MBBS, MD, DM (Cardiology), FACC",
                experience_years=16,
                verification_status=True,
                clinic_name="HeartCare Advanced Center",
                clinic_address="Uttorayon Medical Plaza, Block C, Matigara",
                locality="Matigara",
                city="Siliguri",
                latitude=26.7145,
                longitude=88.3780,
                distance_km=5.5,
                consultation_fee=900,
                rating=4.95,
                reviews_count=320,
                available_today=True,
                availability_info="Available Today: 5:00 PM - 7:30 PM",
                languages="English, Bengali, Hindi",
                about="Dr. Rajesh Iyer is a senior consultant cardiologist specializing in clinical echocardiography, coronary artery diseases, hypertension, and preventive cardiology.",
                phone="+91 98322 45671",
                email="rajesh.iyer@heartcare.example.org",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Priya Patel",
                specialty="Dermatologist",
                qualifications="MBBS, DVD, MD (Dermatology)",
                experience_years=8,
                verification_status=True,
                clinic_name="Glow & Care Skin Clinic",
                clinic_address="Venus More, Hill Cart Road",
                locality="Hill Cart Road",
                city="Siliguri",
                latitude=26.7195,
                longitude=88.4240,
                distance_km=0.9,
                consultation_fee=600,
                rating=4.8,
                reviews_count=142,
                available_today=False,
                availability_info="Next Available: Tomorrow 10:00 AM",
                languages="English, Bengali, Hindi",
                about="Dr. Priya Patel specializes in clinical dermatology, fungal skin infections, acne therapy, hair-loss management, and allergy patch diagnostics.",
                phone="+91 98325 12389",
                email="priya.patel@glowcare.example.com",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Sameer Deshmukh",
                specialty="Dentist",
                qualifications="BDS, MDS (Prosthodontics)",
                experience_years=9,
                verification_status=True,
                clinic_name="SmileCraft Dental Studio",
                clinic_address="Shop 12, Station Road, Pradhan Nagar",
                locality="Pradhan Nagar",
                city="Siliguri",
                latitude=26.7320,
                longitude=88.4190,
                distance_km=1.3,
                consultation_fee=400,
                rating=4.75,
                reviews_count=98,
                available_today=True,
                availability_info="Available Today: 2:00 PM - 6:30 PM",
                languages="English, Bengali, Hindi",
                about="Dr. Sameer provides gentle dental diagnostics, painless root canals, aesthetic tooth restorations, crown prosthetics, and preventive dental checkups.",
                phone="+91 98321 77412",
                email="sameer@smilecraft.example.com",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Kavita Nair",
                specialty="Pediatrician",
                qualifications="MBBS, DCH, MD (Pediatrics) - AIIMS",
                experience_years=12,
                verification_status=True,
                clinic_name="Little Wonders Child Health Clinic",
                clinic_address="Court More, Hospital Road, Hakim Para",
                locality="Hakim Para",
                city="Siliguri",
                latitude=26.7120,
                longitude=88.4330,
                distance_km=1.7,
                consultation_fee=500,
                rating=4.9,
                reviews_count=215,
                available_today=True,
                availability_info="Available Today: 11:00 AM - 3:00 PM",
                languages="English, Bengali, Hindi, Nepali",
                about="Dr. Kavita Nair is a renowned pediatrician with special focus on newborn screening, childhood immunization schedules, developmental milestones, and pediatric asthma.",
                phone="+91 98328 66321",
                email="kavita.nair@littlewonders.example.org",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Arvind Varma",
                specialty="Eye Specialist",
                qualifications="MBBS, MS (Ophthalmology), Fellow Cornea",
                experience_years=14,
                verification_status=True,
                clinic_name="VisionPlus Laser Eye Center",
                clinic_address="Near Champasari More, Sukna Road",
                locality="Champasari",
                city="Siliguri",
                latitude=26.7510,
                longitude=88.4110,
                distance_km=3.3,
                consultation_fee=450,
                rating=4.65,
                reviews_count=87,
                available_today=True,
                availability_info="Available Today: 3:30 PM - 7:00 PM",
                languages="English, Bengali, Hindi",
                about="Dr. Arvind Varma provides computerized eye testing, cataract evaluations, corneal infection management, glaucoma screening, and pediatric squint correction.",
                phone="+91 98323 55902",
                email="arvind.varma@visionplus.example.com",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Rohan Gupta",
                specialty="Orthopedic Surgeon",
                qualifications="MBBS, MS (Orthopedics), Joint Replacement Fellow",
                experience_years=13,
                verification_status=True,
                clinic_name="Bone & Joint Care Clinic",
                clinic_address="Sevoke Road 2nd Mile, Near Checkpost",
                locality="Bhaktinagar",
                city="Siliguri",
                latitude=26.7410,
                longitude=88.4520,
                distance_km=2.6,
                consultation_fee=650,
                rating=4.85,
                reviews_count=165,
                available_today=True,
                availability_info="Available Today: 5:30 PM - 8:30 PM",
                languages="English, Bengali, Hindi, Nepali",
                about="Dr. Rohan Gupta specializes in knee arthritis, spinal disk pain, complex sports ligament trauma, fracture management, and joint replacement therapy.",
                phone="+91 98329 44321",
                email="rohan.gupta@orthospine.example.com",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Meenakshi Sundaram",
                specialty="ENT Specialist",
                qualifications="MBBS, MS (ENT), Head & Neck Surgery",
                experience_years=10,
                verification_status=True,
                clinic_name="Swastha ENT & Sinus Care",
                clinic_address="Military Road, Near Army Camp, Salugara",
                locality="Salugara",
                city="Siliguri",
                latitude=26.7650,
                longitude=88.4680,
                distance_km=5.8,
                consultation_fee=500,
                rating=4.7,
                reviews_count=110,
                available_today=False,
                availability_info="Next Available: Thursday 11:00 AM",
                languages="English, Bengali, Hindi",
                about="Dr. Meenakshi handles sinus endoscopies, chronic allergy rhinitis, pediatric tonsillitis, hearing impairment testing, and vertigo rehabilitation.",
                phone="+91 98324 88234",
                email="meenakshi@swasthaent.example.org",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Sourav Sengupta",
                specialty="General Physician",
                qualifications="MBBS, DNB (Family Medicine)",
                experience_years=8,
                verification_status=True,
                clinic_name="NBU Community Health Practice",
                clinic_address="Opposite NBU Gate 2, Shiv Mandir",
                locality="Shiv Mandir",
                city="Siliguri",
                latitude=26.6980,
                longitude=88.3560,
                distance_km=8.5,
                consultation_fee=350,
                rating=4.8,
                reviews_count=94,
                available_today=True,
                availability_info="Available Today: 9:00 AM - 1:00 PM",
                languages="English, Bengali, Hindi",
                about="Dr. Sourav Sengupta delivers compassionate primary healthcare, seasonal fever management, geriatric checkups, and routine diabetes screening.",
                phone="+91 98326 12345",
                email="sourav.sengupta@nbuhealth.example.com",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            ),
            Doctor(
                name="Dr. Sunita Barman",
                specialty="Gynecologist & Obstetrician",
                qualifications="MBBS, DGO, MS (Obstetrics & Gynecology)",
                experience_years=15,
                verification_status=True,
                clinic_name="Matri Care Maternity & Women Clinic",
                clinic_address="Airport Road, Bihar More, Bagdogra",
                locality="Bagdogra",
                city="Siliguri",
                latitude=26.6930,
                longitude=88.3180,
                distance_km=12.5,
                consultation_fee=550,
                rating=4.9,
                reviews_count=178,
                available_today=True,
                availability_info="Available Today: 4:00 PM - 7:30 PM",
                languages="English, Bengali, Hindi, Nepali",
                about="Dr. Sunita Barman provides prenatal care, high-risk pregnancy monitoring, adolescent gynecological wellness, and menopause counseling.",
                phone="+91 98327 98765",
                email="sunita.barman@matricare.example.com",
                avatar="/static/images/doctor-placeholder.svg",
                is_sample_data=True
            )
        ]
        database.session.add_all(siliguri_doctors)
        database.session.commit()

    # Seed Comprehensive Practo Siliguri Directory (30 Verified Doctors across 10 Localities)
    try:
        from data.practo_doctors import PRACTO_SILIGURI_DOCTORS
        for p_doc in PRACTO_SILIGURI_DOCTORS:
            if not Doctor.query.filter_by(name=p_doc['name']).first():
                database.session.add(Doctor(**p_doc))
        database.session.commit()
    except Exception as e:
        import logging
        logging.getLogger("medinear.models").warning(f'Error seeding Practo Siliguri doctors: {e}')

    # 3. Seed Siliguri Hospitals & Trauma Centers
    if Hospital.query.count() < 7:
        siliguri_hospitals = [
            Hospital(
                name="North Bengal Medical College & Hospital (NBMCH)",
                category="Government Medical College & Tertiary Hospital",
                address="Sushrutanagar, Near North Bengal University, Shiv Mandir",
                locality="Shiv Mandir",
                city="Siliguri",
                latitude=26.6980,
                longitude=88.3560,
                distance_km=8.5,
                emergency_24x7=True,
                icu_beds_available=32,
                emergency_contact="0353 258 5478",
                general_contact="0353 258 5479",
                services_str="24x7 Emergency, Trauma Center, Neonatal ICU (NICU), Dialysis, Blood Bank, Cardiology ICU, Burns Unit",
                rating=4.5,
                verification_status=True,
                is_sample_data=True
            ),
            Hospital(
                name="Siliguri District Hospital",
                category="Government District Hospital",
                address="Court More, Hospital Road, Hakim Para",
                locality="Hakim Para",
                city="Siliguri",
                latitude=26.7120,
                longitude=88.4330,
                distance_km=1.7,
                emergency_24x7=True,
                icu_beds_available=16,
                emergency_contact="0353 253 1184",
                general_contact="0353 253 1185",
                services_str="24x7 Emergency, Maternal Wing, General Surgery, Pediatric Inpatient, Ambulance Service, Pathology Lab",
                rating=4.3,
                verification_status=True,
                is_sample_data=True
            ),
            Hospital(
                name="Neotia Getwel Healthcare Centre",
                category="Super-Specialty Hospital",
                address="Uttorayon Township, National Highway 31, Matigara",
                locality="Matigara",
                city="Siliguri",
                latitude=26.7145,
                longitude=88.3780,
                distance_km=5.5,
                emergency_24x7=True,
                icu_beds_available=24,
                emergency_contact="0353 660 3000",
                general_contact="0353 660 3333",
                services_str="24x7 Trauma Unit, Cardiac ICU, Cath Lab, Neurology, Advanced Dialysis, Multi-Organ Critical Care",
                rating=4.8,
                verification_status=True,
                is_sample_data=True
            ),
            Hospital(
                name="Medica North Bengal Clinic",
                category="Multi-Specialty Private Hospital",
                address="Meghnath Saha Sarani, Pradhan Nagar",
                locality="Pradhan Nagar",
                city="Siliguri",
                latitude=26.7320,
                longitude=88.4190,
                distance_km=1.3,
                emergency_24x7=True,
                icu_beds_available=18,
                emergency_contact="0353 660 9999",
                general_contact="0353 660 9900",
                services_str="24x7 Emergency, Coronary Care Unit (CCU), Critical Care, Orthopedic Surgery, Diagnostic Imaging, 24x7 Pharmacy",
                rating=4.7,
                verification_status=True,
                is_sample_data=True
            ),
            Hospital(
                name="Mitra's Nursing Home & Polyclinic",
                category="General & Surgical Nursing Home",
                address="Venus More, Hill Cart Road",
                locality="Hill Cart Road",
                city="Siliguri",
                latitude=26.7195,
                longitude=88.4240,
                distance_km=0.9,
                emergency_24x7=True,
                icu_beds_available=8,
                emergency_contact="0353 252 2341",
                general_contact="0353 252 2342",
                services_str="24x7 Emergency, Day Care Surgery, Pediatric Inpatient, Pathology Laboratory",
                rating=4.4,
                verification_status=True,
                is_sample_data=True
            ),
            Hospital(
                name="Desun Hospital Siliguri",
                category="Super-Specialty Tertiary Hospital",
                address="Medical Checkpost, Fulbari Bypass Road",
                locality="Bhaktinagar",
                city="Siliguri",
                latitude=26.7410,
                longitude=88.4520,
                distance_km=2.6,
                emergency_24x7=True,
                icu_beds_available=20,
                emergency_contact="0353 711 0000",
                general_contact="0353 711 0001",
                services_str="24x7 Trauma & Burn Unit, Cardiac Surgery, Medical Oncology, Intensive Care",
                rating=4.6,
                verification_status=True,
                is_sample_data=True
            ),
            Hospital(
                name="Dr. Chhang's Super Speciality Hospital",
                category="Specialized Surgical & Critical Care Hospital",
                address="Salugara, Sevoke Road",
                locality="Salugara",
                city="Siliguri",
                latitude=26.7650,
                longitude=88.4680,
                distance_km=5.8,
                emergency_24x7=True,
                icu_beds_available=10,
                emergency_contact="0353 259 0555",
                general_contact="0353 259 0556",
                services_str="24x7 Emergency, ENT & Head-Neck Surgery, Micro-vascular ICU, Ambulance",
                rating=4.6,
                verification_status=True,
                is_sample_data=True
            )
        ]
        database.session.add_all(siliguri_hospitals)
        database.session.commit()

    # 4. Seed Siliguri Pharmacies
    if Pharmacy.query.count() < 8:
        siliguri_pharmacies = [
            Pharmacy(
                name="Apollo Pharmacy (Sevoke Road)",
                address="Near Panitanki More, Sevoke Road",
                locality="Sevoke Road",
                city="Siliguri",
                latitude=26.7360,
                longitude=88.4325,
                distance_km=1.0,
                is_24x7=True,
                home_delivery=True,
                contact="+91 353 254 1122",
                license_number="WB-SLG-PH-2026-001",
                opening_time="24 Hours",
                closing_time="24 Hours",
                rating=4.8,
                reviews_count=210,
                stock_sample_json=json.dumps({
                    "Paracetamol 650mg": "In Stock (45 strips)",
                    "Amoxicillin 500mg": "In Stock (30 strips)",
                    "Azithromycin 500mg": "In Stock (18 strips)",
                    "Metformin 500mg": "In Stock (50 strips)",
                    "Atorvastatin 10mg": "In Stock (22 strips)",
                    "Digital BP Monitor": "In Stock (5 units)",
                    "ORS Electral Sachets": "In Stock (80 packets)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="Frank Ross Pharmacy (Hill Cart Road)",
                address="Venus More, Hill Cart Road",
                locality="Hill Cart Road",
                city="Siliguri",
                latitude=26.7195,
                longitude=88.4240,
                distance_km=0.9,
                is_24x7=True,
                home_delivery=True,
                contact="+91 353 252 6633",
                license_number="WB-SLG-PH-2026-002",
                opening_time="24 Hours",
                closing_time="24 Hours",
                rating=4.7,
                reviews_count=180,
                stock_sample_json=json.dumps({
                    "Insulin Glargine": "In Stock (Cool Storage)",
                    "Pantoprazole 40mg": "In Stock (60 strips)",
                    "Cetirizine 10mg": "In Stock (40 strips)",
                    "Vitamin C Chewable": "In Stock (35 bottles)",
                    "Asthalin Inhaler": "In Stock (12 units)",
                    "Paracetamol 500mg": "In Stock (55 strips)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="MedPlus Pharmacy (Pradhan Nagar)",
                address="Junction Station Road, Pradhan Nagar",
                locality="Pradhan Nagar",
                city="Siliguri",
                latitude=26.7320,
                longitude=88.4190,
                distance_km=1.3,
                is_24x7=False,
                home_delivery=True,
                contact="+91 353 251 7788",
                license_number="WB-SLG-PH-2026-003",
                opening_time="07:30 AM",
                closing_time="11:30 PM",
                rating=4.6,
                reviews_count=140,
                stock_sample_json=json.dumps({
                    "Dolo 650": "In Stock (70 strips)",
                    "Ibuprofen 400mg": "In Stock (25 strips)",
                    "Amlodipine 5mg": "In Stock (40 strips)",
                    "Montelukast 10mg": "In Stock (20 strips)",
                    "Betadine Ointment": "In Stock (15 tubes)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="Sanjivani Chemist & Surgical (Hakim Para)",
                address="Opposite District Hospital Gate, Court Road, Hakim Para",
                locality="Hakim Para",
                city="Siliguri",
                latitude=26.7120,
                longitude=88.4330,
                distance_km=1.7,
                is_24x7=True,
                home_delivery=False,
                contact="+91 353 253 4455",
                license_number="WB-SLG-PH-2026-004",
                opening_time="24 Hours",
                closing_time="24 Hours",
                rating=4.5,
                reviews_count=95,
                stock_sample_json=json.dumps({
                    "Emergency IV Fluids (NS/RL)": "In Stock (100 bottles)",
                    "Sterile Surgical Gauze": "In Stock (80 packs)",
                    "Post-Surgery Dressing": "In Stock (50 packs)",
                    "Ceftriaxone Injection": "In Stock (30 vials)",
                    "Paracetamol Infusion": "In Stock (25 units)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="Getwel MediStore (Matigara)",
                address="Near Neotia Getwel Hospital, Uttorayon, Matigara",
                locality="Matigara",
                city="Siliguri",
                latitude=26.7145,
                longitude=88.3780,
                distance_km=5.5,
                is_24x7=True,
                home_delivery=True,
                contact="+91 353 660 3050",
                license_number="WB-SLG-PH-2026-005",
                opening_time="24 Hours",
                closing_time="24 Hours",
                rating=4.9,
                reviews_count=230,
                stock_sample_json=json.dumps({
                    "Clopidogrel 75mg": "In Stock (40 strips)",
                    "Enoxaparin Injection": "In Stock (20 syringes)",
                    "Meropenem 1g": "In Stock (15 vials)",
                    "Paracetamol 650mg": "In Stock (60 strips)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="Lifeline 24x7 Chemist (Shiv Mandir)",
                address="Opposite NBMCH Emergency Gate, Sushrutanagar, Shiv Mandir",
                locality="Shiv Mandir",
                city="Siliguri",
                latitude=26.6980,
                longitude=88.3560,
                distance_km=8.5,
                is_24x7=True,
                home_delivery=False,
                contact="+91 353 258 5999",
                license_number="WB-SLG-PH-2026-006",
                opening_time="24 Hours",
                closing_time="24 Hours",
                rating=4.6,
                reviews_count=190,
                stock_sample_json=json.dumps({
                    "Trauma First Aid Kit": "In Stock (25 kits)",
                    "Anti-Snake Venom (ASV)": "Contact pharmacy to confirm availability",
                    "Blood Transfusion Sets": "In Stock (40 units)",
                    "Tetanus Toxoid Injection": "In Stock (50 ampoules)",
                    "Paracetamol 500mg": "In Stock (90 strips)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="Green Cross Pharmacy (Salugara)",
                address="Sevoke Road, Near Salugara Monastery Gate",
                locality="Salugara",
                city="Siliguri",
                latitude=26.7650,
                longitude=88.4680,
                distance_km=5.8,
                is_24x7=False,
                home_delivery=True,
                contact="+91 353 259 8811",
                license_number="WB-SLG-PH-2026-007",
                opening_time="08:00 AM",
                closing_time="10:30 PM",
                rating=4.5,
                reviews_count=85,
                stock_sample_json=json.dumps({
                    "Paracetamol 650mg": "In Stock (35 strips)",
                    "Cough Syrup (Benadryl)": "In Stock (20 bottles)",
                    "Herbal Antacid": "In Stock (30 packs)",
                    "Multivitamin Capsules": "In Stock (40 strips)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            ),
            Pharmacy(
                name="Bagdogra Airport Health Medicos (Bagdogra)",
                address="NH31, Near Bagdogra Airport More",
                locality="Bagdogra",
                city="Siliguri",
                latitude=26.6930,
                longitude=88.3180,
                distance_km=12.5,
                is_24x7=True,
                home_delivery=True,
                contact="+91 353 255 1200",
                license_number="WB-SLG-PH-2026-008",
                opening_time="24 Hours",
                closing_time="24 Hours",
                rating=4.7,
                reviews_count=115,
                stock_sample_json=json.dumps({
                    "Motion Sickness (Avomine)": "In Stock (50 strips)",
                    "Paracetamol 650mg": "In Stock (40 strips)",
                    "ORS Ready Drinks": "In Stock (60 tetra-packs)",
                    "N95 Protective Masks": "In Stock (100 pcs)",
                    "Hand Sanitizer (100ml)": "In Stock (45 bottles)"
                }),
                last_updated_stock=get_utc_now(),
                verification_status=True,
                is_sample_data=True
            )
        ]
        database.session.add_all(siliguri_pharmacies)
        database.session.commit()

    # 5. Seed Medicine Inventory Records (Legacy table)
    if MedicineInventory.query.count() == 0:
        inv_list = []
        for pharm in Pharmacy.query.all():
            stock_data = {}
            if pharm.stock_sample_json:
                try:
                    stock_data = json.loads(pharm.stock_sample_json)
                except Exception:
                    pass
            for med_name, status in stock_data.items():
                inv_list.append(MedicineInventory(
                    pharmacy_id=pharm.id,
                    medicine_name=med_name,
                    stock_status=status if isinstance(status, str) else "In Stock",
                    updated_at=pharm.last_updated_stock or get_utc_now()
                ))
        if inv_list:
            database.session.add_all(inv_list)
            database.session.commit()

    # 6. Seed Demonstration Appointments
    if Appointment.query.count() == 0:
        demo_user = User.query.filter_by(email="patient@example.com").first()
        doc1 = Doctor.query.filter_by(name="Dr. Ananya Sharma").first()
        doc2 = Doctor.query.filter_by(name="Dr. Rajesh Iyer").first()
        doc4 = Doctor.query.filter_by(name="Dr. Sameer Deshmukh").first()

        sample_appointments = []
        if doc1:
            sample_appointments.append(Appointment(
                booking_ref="APT-9041",
                user_id=demo_user.id if demo_user else None,
                doctor_id=doc1.id,
                patient_name="Arun Kumar",
                patient_phone="9876543210",
                patient_email="patient@example.com",
                appointment_date="2026-10-20",
                time_slot="05:30 PM",
                mode="In-Person Clinic Visit",
                symptoms="Follow-up checkup for routine blood panel review",
                fee="₹500",
                status="Confirmed"
            ))
        if doc2:
            sample_appointments.append(Appointment(
                booking_ref="APT-8822",
                user_id=demo_user.id if demo_user else None,
                doctor_id=doc2.id,
                patient_name="Arun Kumar",
                patient_phone="9876543210",
                patient_email="patient@example.com",
                appointment_date="2026-10-25",
                time_slot="06:00 PM",
                mode="Cardiology Consultation",
                symptoms="Hypertension monitoring and ECG evaluation",
                fee="₹900",
                status="Pending"
            ))
        if doc4:
            sample_appointments.append(Appointment(
                booking_ref="APT-7104",
                user_id=demo_user.id if demo_user else None,
                doctor_id=doc4.id,
                patient_name="Arun Kumar",
                patient_phone="9876543210",
                patient_email="patient@example.com",
                appointment_date="2026-09-28",
                time_slot="03:00 PM",
                mode="Dental Scaling & Checkup",
                symptoms="Routine teeth cleaning",
                fee="₹400",
                status="Completed"
            ))
        database.session.add_all(sample_appointments)
        database.session.commit()

    # 7. Seed Healthcare Products Catalogue (32 Authentic Indian Medicines & Supplies)
    if Product.query.count() == 0:
        catalog_products = [
            # Fever & Pain Relief
            Product(
                sku="MED-DOLO-650",
                name="Dolo 650 Tablet",
                generic_name="Paracetamol 650mg",
                brand="Micro Labs",
                manufacturer="Micro Labs Ltd.",
                category="Fever & Pain Relief",
                dosage_form="Tablet",
                pack_size="Strip of 15 tablets",
                description="Fast-acting antipyretic and analgesic for fever, body ache, mild osteoarthritis, and headache.",
                usage_instructions="Take 1 tablet every 6 to 8 hours as prescribed. Do not exceed 4 tablets in 24 hours.",
                side_effects="Rare: mild nausea or skin rash. Avoid alcohol while taking paracetamol.",
                base_mrp=35.0,
                selling_price=30.0,
                discount_percent=14,
                image_url="/static/images/medicines/dolo650.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-CALPOL-500",
                name="Calpol 500mg Tablet",
                generic_name="Paracetamol 500mg",
                brand="GSK",
                manufacturer="GlaxoSmithKline Pharmaceuticals",
                category="Fever & Pain Relief",
                dosage_form="Tablet",
                pack_size="Strip of 15 tablets",
                description="Standard paracetamol formulation for prompt reduction of mild to moderate fever and body discomfort.",
                usage_instructions="1 tablet orally after meals up to 3 times a day as required.",
                side_effects="Generally safe when used within recommended dosage limits.",
                base_mrp=22.0,
                selling_price=19.5,
                discount_percent=11,
                image_url="/static/images/medicines/calpol.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-COMBIFLAM",
                name="Combiflam Tablet",
                generic_name="Ibuprofen 400mg + Paracetamol 325mg",
                brand="Sanofi",
                manufacturer="Sanofi India Ltd.",
                category="Fever & Pain Relief",
                dosage_form="Tablet",
                pack_size="Strip of 20 tablets",
                description="Dual-action anti-inflammatory and pain reliever for toothache, muscular sprains, and back pain.",
                usage_instructions="Take 1 tablet after meals with plenty of water. Not recommended on an empty stomach.",
                side_effects="May cause stomach upset or acid reflux in sensitive patients.",
                base_mrp=48.0,
                selling_price=42.0,
                discount_percent=12,
                image_url="/static/images/medicines/combiflam.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-MEFTAL-SPAS",
                name="Meftal-Spas Tablet",
                generic_name="Mefenamic Acid 250mg + Dicyclomine 10mg",
                brand="Blue Cross",
                manufacturer="Blue Cross Laboratories Ltd.",
                category="Fever & Pain Relief",
                dosage_form="Tablet",
                pack_size="Strip of 10 tablets",
                description="Antispasmodic and analgesic for acute spasmodic abdominal cramps, colic, and menstrual pain.",
                usage_instructions="As directed by physician. Take after food with water.",
                side_effects="Dizziness, dry mouth, blurred vision in rare cases.",
                base_mrp=56.0,
                selling_price=49.0,
                discount_percent=12,
                image_url="/static/images/medicines/meftal_spas.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-VOLINI-GEL",
                name="Volini Joint & Muscle Pain Relief Gel",
                generic_name="Diclofenac Diethylamine + Methyl Salicylate + Menthol",
                brand="Sun Pharma",
                manufacturer="Sun Pharmaceutical Industries Ltd.",
                category="Fever & Pain Relief",
                dosage_form="Gel",
                pack_size="Tube of 50g",
                description="Fast-absorbing topical pain relief gel for neck, back, knee joint arthritis, and sports strain.",
                usage_instructions="Apply thin layer gently to affected areas 3-4 times daily. Do not apply to broken skin.",
                side_effects="Mild local warmth or skin redness.",
                base_mrp=165.0,
                selling_price=145.0,
                discount_percent=12,
                image_url="/static/images/medicines/volini.svg",
                is_prescription_required=False,
                is_active=True
            ),

            # Antibiotics & Anti-Infectives (Rx Required)
            Product(
                sku="MED-AUGMENTIN-625",
                name="Augmentin 625 Duo Tablet",
                generic_name="Amoxicillin 500mg + Clavulanic Acid 125mg",
                brand="GSK",
                manufacturer="GlaxoSmithKline",
                category="Antibiotics & Anti-Infectives",
                dosage_form="Tablet",
                pack_size="Strip of 10 tablets",
                description="Broad-spectrum penicillin antibiotic for respiratory tract infections, sinusitis, ENT, and skin infections.",
                usage_instructions="Strictly as prescribed by a licensed doctor. Must complete entire course.",
                side_effects="Mild diarrhea, nausea, abdominal discomfort.",
                base_mrp=225.0,
                selling_price=204.0,
                discount_percent=9,
                image_url="/static/images/medicines/augmentin.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-AZITHRAL-500",
                name="Azithral 500 Tablet",
                generic_name="Azithromycin 500mg",
                brand="Alembic",
                manufacturer="Alembic Pharmaceuticals Ltd.",
                category="Antibiotics & Anti-Infectives",
                dosage_form="Tablet",
                pack_size="Strip of 5 tablets",
                description="Macrolide antibiotic indicated for bacterial pharyngitis, bronchitis, and soft-tissue infections.",
                usage_instructions="Take once daily 1 hour before or 2 hours after meals for 3 to 5 days as prescribed.",
                side_effects="Nausea, gastrointestinal cramps, transient taste alteration.",
                base_mrp=135.0,
                selling_price=120.0,
                discount_percent=11,
                image_url="/static/images/medicines/azithral.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-TAXIM-O-200",
                name="Taxim-O 200 Tablet",
                generic_name="Cefixime 200mg",
                brand="Alkem",
                manufacturer="Alkem Laboratories Ltd.",
                category="Antibiotics & Anti-Infectives",
                dosage_form="Tablet",
                pack_size="Strip of 10 tablets",
                description="Oral 3rd-generation cephalosporin for uncomplicated urinary tract and typhoid infections.",
                usage_instructions="Take twice daily after food under qualified medical guidance.",
                side_effects="Loose stools, indigestion, headache.",
                base_mrp=125.0,
                selling_price=112.0,
                discount_percent=10,
                image_url="/static/images/medicines/taximo.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-CIFRAN-500",
                name="Cifran 500 Tablet",
                generic_name="Ciprofloxacin 500mg",
                brand="Sun Pharma",
                manufacturer="Sun Pharmaceutical Industries Ltd.",
                category="Antibiotics & Anti-Infectives",
                dosage_form="Tablet",
                pack_size="Strip of 10 tablets",
                description="Fluoroquinolone antibiotic for bacterial gastroenteritis, bone infections, and severe UTI.",
                usage_instructions="Take twice daily with copious fluids. Avoid concurrent antacids or dairy.",
                side_effects="Nausea, tendon discomfort, light sensitivity.",
                base_mrp=52.0,
                selling_price=46.0,
                discount_percent=11,
                image_url="/static/images/medicines/cifran.svg",
                is_prescription_required=True,
                is_active=True
            ),

            # Diabetes Care
            Product(
                sku="MED-GLYCOMET-GP2",
                name="Glycomet-GP 2 Tablet",
                generic_name="Glimepiride 2mg + Metformin 500mg (SR)",
                brand="USV",
                manufacturer="USV Pvt. Ltd.",
                category="Diabetes Care",
                dosage_form="Tablet",
                pack_size="Strip of 15 tablets",
                description="Combination anti-diabetic formulation for glycemic control in adult Type 2 Diabetes Mellitus.",
                usage_instructions="Take once daily with morning breakfast or main meal as prescribed.",
                side_effects="Risk of hypoglycemia if meals are skipped, metallic taste, nausea.",
                base_mrp=155.0,
                selling_price=138.0,
                discount_percent=11,
                image_url="/static/images/medicines/glycomet.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-ACCU-CHECK-STRIPS",
                name="Accu-Chek Active 50 Glucose Test Strips",
                generic_name="Blood Glucose Diagnostic Test Strips",
                brand="Roche",
                manufacturer="Roche Diabetes Care India",
                category="Diabetes Care",
                dosage_form="Device",
                pack_size="Box of 50 test strips",
                description="Precision capillary blood glucose test strips for regular self-monitoring of blood sugar.",
                usage_instructions="Insert strip into Accu-Chek Active meter, apply small blood drop, read result in 5 seconds.",
                side_effects="None.",
                base_mrp=1075.0,
                selling_price=950.0,
                discount_percent=12,
                image_url="/static/images/medicines/accuchek.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-LANTUS-SOLOSTAR",
                name="Lantus 100IU/ml SoloStar Prefilled Pen",
                generic_name="Insulin Glargine 100 Units/ml",
                brand="Sanofi",
                manufacturer="Sanofi India Ltd.",
                category="Diabetes Care",
                dosage_form="Injection",
                pack_size="1 prefilled pen of 3ml",
                description="Once-daily long-acting basal insulin analog for 24-hour baseline blood glucose control.",
                usage_instructions="Subcutaneous injection once daily at the same time every day. Store between 2°C to 8°C.",
                side_effects="Hypoglycemia, local injection site lipodystrophy.",
                base_mrp=735.0,
                selling_price=680.0,
                discount_percent=7,
                image_url="/static/images/medicines/lantus.svg",
                is_prescription_required=True,
                is_active=True
            ),

            # Cardiac & Blood Pressure
            Product(
                sku="MED-TELMA-40",
                name="Telma 40 Tablet",
                generic_name="Telmisartan 40mg",
                brand="Glenmark",
                manufacturer="Glenmark Pharmaceuticals Ltd.",
                category="Cardiac & Blood Pressure",
                dosage_form="Tablet",
                pack_size="Strip of 30 tablets",
                description="Angiotensin II receptor antagonist for essential hypertension and cardiovascular risk reduction.",
                usage_instructions="Take 1 tablet daily with or without food at the same time each day.",
                side_effects="Dizziness, mild hypotension, sinus congestion.",
                base_mrp=155.0,
                selling_price=138.0,
                discount_percent=11,
                image_url="/static/images/medicines/telma.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-AMLONG-5",
                name="Amlong 5 Tablet",
                generic_name="Amlodipine 5mg",
                brand="Micro Labs",
                manufacturer="Micro Labs Ltd.",
                category="Cardiac & Blood Pressure",
                dosage_form="Tablet",
                pack_size="Strip of 15 tablets",
                description="Calcium channel blocker for management of high blood pressure and chronic stable angina.",
                usage_instructions="Take 1 tablet daily as advised by your cardiologist.",
                side_effects="Peripheral ankle swelling, flushing, fatigue.",
                base_mrp=49.0,
                selling_price=42.0,
                discount_percent=14,
                image_url="/static/images/medicines/amlong.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-ATORVA-10",
                name="Atorva 10 Tablet",
                generic_name="Atorvastatin 10mg",
                brand="Zydus",
                manufacturer="Zydus Cadila",
                category="Cardiac & Blood Pressure",
                dosage_form="Tablet",
                pack_size="Strip of 15 tablets",
                description="HMG-CoA reductase inhibitor (statin) to lower LDL bad cholesterol and prevent heart attacks.",
                usage_instructions="Take 1 tablet at night after dinner.",
                side_effects="Muscle aches, mild liver enzyme changes, constipation.",
                base_mrp=108.0,
                selling_price=94.0,
                discount_percent=13,
                image_url="/static/images/medicines/atorva.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-ECOSPRIN-75",
                name="Ecosprin 75 Tablet",
                generic_name="Aspirin Gastro-Resistant 75mg",
                brand="USV",
                manufacturer="USV Pvt. Ltd.",
                category="Cardiac & Blood Pressure",
                dosage_form="Tablet",
                pack_size="Strip of 14 tablets",
                description="Low-dose antiplatelet agent for secondary prevention of stroke, angina, and arterial thrombosis.",
                usage_instructions="Swallow whole with food. Do not crush or chew.",
                side_effects="Mild stomach irritation, increased bleeding tendency.",
                base_mrp=6.5,
                selling_price=5.5,
                discount_percent=15,
                image_url="/static/images/medicines/ecosprin.svg",
                is_prescription_required=True,
                is_active=True
            ),

            # Digestive & Acidity
            Product(
                sku="MED-PAN-D",
                name="Pan-D Capsule",
                generic_name="Pantoprazole 40mg + Domperidone 30mg (SR)",
                brand="Alkem",
                manufacturer="Alkem Laboratories Ltd.",
                category="Digestive & Acidity",
                dosage_form="Capsule",
                pack_size="Strip of 15 capsules",
                description="Proton pump inhibitor with prokinetic agent for GERD, acid reflux, heartburn, and nausea.",
                usage_instructions="Take 1 capsule early morning empty stomach 30 minutes before breakfast.",
                side_effects="Dry mouth, transient headache, mild diarrhea.",
                base_mrp=215.0,
                selling_price=189.0,
                discount_percent=12,
                image_url="/static/images/medicines/pand.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-OMEZ-20",
                name="Omez 20 Capsule",
                generic_name="Omeprazole 20mg",
                brand="Dr. Reddy's",
                manufacturer="Dr. Reddy's Laboratories Ltd.",
                category="Digestive & Acidity",
                dosage_form="Capsule",
                pack_size="Strip of 20 capsules",
                description="Standard acid suppressor for relief of gastritis, peptic ulcers, and recurrent sour belching.",
                usage_instructions="Take 1 capsule on an empty stomach in the morning.",
                side_effects="Flatulence, abdominal cramps, headache.",
                base_mrp=68.0,
                selling_price=58.0,
                discount_percent=14,
                image_url="/static/images/medicines/omez.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-DIGENE-GEL",
                name="Digene Antacid Gel Mint 200ml",
                generic_name="Magnesium Hydroxide + Aluminium Hydroxide + Simethicone",
                brand="Abbott",
                manufacturer="Abbott India Ltd.",
                category="Digestive & Acidity",
                dosage_form="Syrup",
                pack_size="Bottle of 200ml",
                description="Cool mint-flavored liquid antacid providing rapid cooling relief from severe heartburn and gas pain.",
                usage_instructions="Take 2 teaspoonfuls (10ml) after meals and at bedtime as needed.",
                side_effects="Rare: mild laxative effect.",
                base_mrp=158.0,
                selling_price=142.0,
                discount_percent=10,
                image_url="/static/images/medicines/digene.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-ELECTRAL-ORS",
                name="Electral ORS WHO Formula Powder 21.8g",
                generic_name="Oral Rehydration Salts (WHO Formula)",
                brand="FDC",
                manufacturer="FDC Ltd.",
                category="Digestive & Acidity",
                dosage_form="Sachet",
                pack_size="Sachet of 21.8g",
                description="Scientifically balanced rehydration formula for dehydration caused by diarrhea, vomiting, and heat exhaustion.",
                usage_instructions="Dissolve entire contents of packet into exactly 1 litre of clean drinking water.",
                side_effects="None when properly diluted.",
                base_mrp=23.0,
                selling_price=21.0,
                discount_percent=8,
                image_url="/static/images/medicines/electral.svg",
                is_prescription_required=False,
                is_active=True
            ),

            # Respiratory, Cough & Allergy
            Product(
                sku="MED-ASTHALIN-INHALER",
                name="Asthalin 100mcg CFC-Free Inhaler",
                generic_name="Salbutamol 100mcg per actuation",
                brand="Cipla",
                manufacturer="Cipla Ltd.",
                category="Respiratory, Cough & Allergy",
                dosage_form="Inhaler",
                pack_size="Canister of 200 metered doses",
                description="Fast-acting bronchodilator for rapid relief of acute bronchospasm, asthma attacks, and COPD wheezing.",
                usage_instructions="1-2 puffs inhaled as needed for sudden breathlessness. Rinse mouth after use.",
                side_effects="Tremors in fingers, tachycardia, transient nervousness.",
                base_mrp=175.0,
                selling_price=158.0,
                discount_percent=10,
                image_url="/static/images/medicines/asthalin.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-BUDECORT-200",
                name="Budecort 200 Inhaler",
                generic_name="Budesonide 200mcg",
                brand="Cipla",
                manufacturer="Cipla Ltd.",
                category="Respiratory, Cough & Allergy",
                dosage_form="Inhaler",
                pack_size="Canister of 200 metered doses",
                description="Maintenance corticosteroid inhaler to prevent asthma flare-ups and reduce bronchial airway inflammation.",
                usage_instructions="1 puff twice daily continuously as prescribed. Always gargle with water post-inhalation.",
                side_effects="Oral thrush (prevented by rinsing), throat irritation.",
                base_mrp=398.0,
                selling_price=360.0,
                discount_percent=10,
                image_url="/static/images/medicines/budecort.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-ASCORIL-LS",
                name="Ascoril LS Syrup 100ml",
                generic_name="Levosalbutamol + Ambroxol + Guaiphenesin",
                brand="Glenmark",
                manufacturer="Glenmark Pharmaceuticals Ltd.",
                category="Respiratory, Cough & Allergy",
                dosage_form="Syrup",
                pack_size="Bottle of 100ml",
                description="Triple action expectorant to liquefy sticky mucus, clear chest congestion, and ease wet cough.",
                usage_instructions="5ml to 10ml three times daily after food. Shake well before use.",
                side_effects="Mild palpitations, drowsiness, nausea.",
                base_mrp=125.0,
                selling_price=112.0,
                discount_percent=10,
                image_url="/static/images/medicines/ascoril.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-ALLEGRA-120",
                name="Allegra 120mg Tablet",
                generic_name="Fexofenadine Hydrochloride 120mg",
                brand="Sanofi",
                manufacturer="Sanofi India Ltd.",
                category="Respiratory, Cough & Allergy",
                dosage_form="Tablet",
                pack_size="Strip of 10 tablets",
                description="Non-sedating modern antihistamine for seasonal allergic rhinitis, runny nose, sneezing, and hives.",
                usage_instructions="Take 1 tablet once daily with water. Avoid fruit juices within 2 hours of dose.",
                side_effects="Non-drowsy. Rare mild headache.",
                base_mrp=228.0,
                selling_price=205.0,
                discount_percent=10,
                image_url="/static/images/medicines/allegra.svg",
                is_prescription_required=False,
                is_active=True
            ),

            # Skin, Antiseptic & Wound Care
            Product(
                sku="MED-BETADINE-OINT",
                name="Betadine 5% Antiseptic Ointment 20g",
                generic_name="Povidone-Iodine 5% w/w",
                brand="Win-Medicare",
                manufacturer="Win-Medicare Pvt. Ltd.",
                category="Skin & Antiseptics",
                dosage_form="Ointment",
                pack_size="Tube of 20g",
                description="Broad-spectrum microbicidal ointment for cuts, burns, scrapes, and post-operative wound dressing.",
                usage_instructions="Clean wound and apply sparingly 1 to 2 times daily. May cover with sterile bandage.",
                side_effects="Transient stinging on open wounds.",
                base_mrp=82.0,
                selling_price=74.0,
                discount_percent=10,
                image_url="/static/images/medicines/betadine.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-CANDID-B",
                name="Candid-B Skin Cream 20g",
                generic_name="Clotrimazole 1% + Beclomethasone 0.025%",
                brand="Glenmark",
                manufacturer="Glenmark Pharmaceuticals Ltd.",
                category="Skin & Antiseptics",
                dosage_form="Cream",
                pack_size="Tube of 20g",
                description="Antifungal with mild steroid for itchy ringworm, athlete's foot, sweat rashes, and fungal eczema.",
                usage_instructions="Apply thin film to affected skin twice daily for 1 to 2 weeks as advised.",
                side_effects="Local burning or skin thinning if used excessively.",
                base_mrp=168.0,
                selling_price=149.0,
                discount_percent=11,
                image_url="/static/images/medicines/candidb.svg",
                is_prescription_required=True,
                is_active=True
            ),
            Product(
                sku="MED-DETTOL-250",
                name="Dettol Antiseptic Liquid 250ml",
                generic_name="Chloroxylenol Antiseptic Solution",
                brand="Reckitt",
                manufacturer="Reckitt Benckiser India",
                category="Skin & Antiseptics",
                dosage_form="Liquid",
                pack_size="Bottle of 250ml",
                description="Trusted household antiseptic for first-aid wound disinfection, personal hygiene, and surface cleaning.",
                usage_instructions="Dilute 1 cap in water for washing cuts and scrapes.",
                side_effects="Do not swallow. Keep away from eyes.",
                base_mrp=160.0,
                selling_price=145.0,
                discount_percent=9,
                image_url="/static/images/medicines/dettol.svg",
                is_prescription_required=False,
                is_active=True
            ),

            # Vitamins, Minerals & First Aid Devices
            Product(
                sku="MED-SHELCAL-500",
                name="Shelcal 500 Tablet",
                generic_name="Calcium Carbonate 1250mg + Vitamin D3 250 IU",
                brand="Torrent",
                manufacturer="Torrent Pharmaceuticals Ltd.",
                category="Vitamins & Supplements",
                dosage_form="Tablet",
                pack_size="Strip of 15 tablets",
                description="Essential calcium and vitamin D3 supplement for bone density, osteoporosis prevention, and joint vitality.",
                usage_instructions="Take 1 tablet daily after lunch or dinner with a glass of water.",
                side_effects="Mild constipation or bloating in rare cases.",
                base_mrp=138.0,
                selling_price=122.0,
                discount_percent=12,
                image_url="/static/images/medicines/shelcal.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-BECOSULES",
                name="Becosules Performance Capsule",
                generic_name="B-Complex Vitamins + Vitamin C + Zinc",
                brand="Pfizer",
                manufacturer="Pfizer Ltd.",
                category="Vitamins & Supplements",
                dosage_form="Capsule",
                pack_size="Strip of 15 capsules",
                description="High-potency vitamin B-complex with zinc for immunity boosting, mouth ulcers, and physical energy.",
                usage_instructions="1 capsule daily after a meal.",
                side_effects="Harmless bright yellow discoloration of urine.",
                base_mrp=58.0,
                selling_price=49.0,
                discount_percent=15,
                image_url="/static/images/medicines/becosules.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-LIMCEE-500",
                name="Limcee 500mg Chewable Tablet (Orange)",
                generic_name="Vitamin C (Ascorbic Acid) 500mg",
                brand="Abbott",
                manufacturer="Abbott Healthcare Pvt. Ltd.",
                category="Vitamins & Supplements",
                dosage_form="Tablet",
                pack_size="Strip of 15 chewable tablets",
                description="Chewable vitamin C antioxidant for cellular immunity, wound healing, and collagen synthesis.",
                usage_instructions="Chew 1 tablet daily. Do not swallow whole.",
                side_effects="Safe and well-tolerated.",
                base_mrp=26.0,
                selling_price=22.0,
                discount_percent=15,
                image_url="/static/images/medicines/limcee.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-DIGITAL-THERMO",
                name="Dr. Morepen Digital Thermometer MT-100",
                generic_name="Digital Clinical Oral & Axillary Thermometer",
                brand="Dr. Morepen",
                manufacturer="Morepen Laboratories Ltd.",
                category="First Aid & Devices",
                dosage_form="Device",
                pack_size="1 unit with protective case",
                description="Accurate, 60-second digital temperature measurement with fever alarm beep and auto-shutoff.",
                usage_instructions="Place under tongue or armpit until beep sounds.",
                side_effects="None.",
                base_mrp=195.0,
                selling_price=165.0,
                discount_percent=15,
                image_url="/static/images/medicines/thermometer.svg",
                is_prescription_required=False,
                is_active=True
            ),
            Product(
                sku="MED-OMRON-BP",
                name="Omron HEM-7120 Digital Blood Pressure Monitor",
                generic_name="Automatic Upper Arm Digital BP Monitor",
                brand="Omron",
                manufacturer="Omron Healthcare India",
                category="First Aid & Devices",
                dosage_form="Device",
                pack_size="1 monitor with arm cuff",
                description="Clinically validated digital blood pressure monitor with Intellisense technology and hypertension indicator.",
                usage_instructions="Wrap cuff around left upper arm at heart level and press Start.",
                side_effects="None.",
                base_mrp=2290.0,
                selling_price=1890.0,
                discount_percent=17,
                image_url="/static/images/medicines/omron.svg",
                is_prescription_required=False,
                is_active=True
            )
        ]
        database.session.add_all(catalog_products)
        database.session.commit()

    # 8. Seed Pharmacy Inventories (Connecting Products to Siliguri Pharmacies)
    if PharmacyInventory.query.count() == 0:
        pharmacies = Pharmacy.query.all()
        products = Product.query.all()
        inv_entries = []

        for p_idx, pharm in enumerate(pharmacies):
            for prod_idx, prod in enumerate(products):
                # Distribute inventory with realistic stock variances across Siliguri pharmacies
                base_stock = 25 + ((p_idx * 7 + prod_idx * 11) % 45)
                # Keep a couple items low-stock for testing alerts
                if prod_idx in [3, 8] and p_idx == 0:
                    base_stock = 6 # Low stock trigger (< 10)
                elif prod_idx == 11 and p_idx > 2:
                    base_stock = 0 # Out of stock at certain pharmacies

                inv_entries.append(PharmacyInventory(
                    pharmacy_id=pharm.id,
                    product_id=prod.id,
                    stock_quantity=base_stock,
                    reserved_quantity=0,
                    unit_price=prod.selling_price,
                    is_available=(base_stock > 0),
                    reorder_threshold=10,
                    last_restocked_at=get_utc_now()
                ))

        database.session.add_all(inv_entries)
        database.session.commit()

    # 9. Seed Siliguri Diagnostic Laboratories
    if Laboratory.query.count() == 0:
        labs = [
            Laboratory(
                name="Dr. Lal PathLabs (Sevoke Road)",
                address="Opposite Planet Mall, 2nd Mile, Sevoke Road",
                locality="Sevoke Road",
                city="Siliguri",
                latitude=26.7360,
                longitude=88.4325,
                distance_km=1.0,
                contact="+91 353 254 8800",
                accreditation="NABL & CAP Certified National Reference Lab",
                rating=4.8,
                home_collection_enabled=True,
                opening_hours="07:00 AM - 08:30 PM",
                is_sample_data=True
            ),
            Laboratory(
                name="SRL Diagnostics / Agilus (Hill Cart Road)",
                address="Venus More, Near Central Bank, Hill Cart Road",
                locality="Hill Cart Road",
                city="Siliguri",
                latitude=26.7195,
                longitude=88.4240,
                distance_km=0.9,
                contact="+91 353 252 7711",
                accreditation="NABL Accredited Diagnostics Chain",
                rating=4.7,
                home_collection_enabled=True,
                opening_hours="07:00 AM - 08:00 PM",
                is_sample_data=True
            ),
            Laboratory(
                name="Suraksha Diagnostic & Clinic (Matigara)",
                address="City Centre Commercial Block, NH31, Matigara",
                locality="Matigara",
                city="Siliguri",
                latitude=26.7145,
                longitude=88.3780,
                distance_km=5.5,
                contact="+91 353 660 7000",
                accreditation="NABL Accredited & High-Resolution Imaging",
                rating=4.6,
                home_collection_enabled=True,
                opening_hours="06:30 AM - 09:00 PM",
                is_sample_data=True
            ),
            Laboratory(
                name="NBMCH Central Pathology & Diagnostics (Shiv Mandir)",
                address="Medical College Campus, Sushrutanagar, Shiv Mandir",
                locality="Shiv Mandir",
                city="Siliguri",
                latitude=26.6980,
                longitude=88.3560,
                distance_km=8.5,
                contact="+91 353 258 5480",
                accreditation="Government Medical College Tertiary Pathology Lab",
                rating=4.5,
                home_collection_enabled=False,
                opening_hours="24x7 Emergency / OPD: 08:00 AM - 02:00 PM",
                is_sample_data=True
            )
        ]
        database.session.add_all(labs)
        database.session.commit()

    # 10. Seed Diagnostic Lab Tests
    if LabTest.query.count() == 0:
        lab_lal = Laboratory.query.filter_by(name="Dr. Lal PathLabs (Sevoke Road)").first()
        lab_srl = Laboratory.query.filter_by(name="SRL Diagnostics / Agilus (Hill Cart Road)").first()
        lab_suraksha = Laboratory.query.filter_by(name="Suraksha Diagnostic & Clinic (Matigara)").first()

        lab_tests = [
            LabTest(
                lab_id=lab_lal.id if lab_lal else 1,
                test_code="LAB-CBC",
                test_name="Complete Blood Count (CBC with ESR)",
                category="Routine Blood Tests",
                description="Comprehensive evaluation of red blood cells, white blood cells, platelets, hemoglobin, and infection markers.",
                fasting_required=False,
                preparation_notes="No special preparation required. Routine sample collection.",
                mrp=450.0,
                price=350.0,
                turnaround_hours=12,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_lal.id if lab_lal else 1,
                test_code="LAB-LIPID",
                test_name="Lipid Profile (Cholesterol, HDL, LDL, Triglycerides)",
                category="Lipid & Cardiac",
                description="Measures total cholesterol, good HDL, bad LDL, and triglycerides to evaluate cardiovascular stroke and heart risk.",
                fasting_required=True,
                preparation_notes="10 to 12 hours overnight fasting mandatory. Water is allowed.",
                mrp=800.0,
                price=650.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_lal.id if lab_lal else 1,
                test_code="LAB-HBA1C",
                test_name="HbA1c (Glycosylated Hemoglobin Test)",
                category="Diabetic Profiles",
                description="Accurately assesses 3-month average blood glucose control for diabetes diagnosis and tracking.",
                fasting_required=False,
                preparation_notes="Fasting not required. Can be done anytime during the day.",
                mrp=550.0,
                price=420.0,
                turnaround_hours=12,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_srl.id if lab_srl else 2,
                test_code="LAB-LFT",
                test_name="Liver Function Test (LFT 11 Parameters)",
                category="Liver & Kidney",
                description="Evaluates liver enzymes (SGOT, SGPT, ALP), total protein, albumin, and bilirubin levels.",
                fasting_required=True,
                preparation_notes="8 to 10 hours fasting recommended for optimal accuracy.",
                mrp=900.0,
                price=720.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_srl.id if lab_srl else 2,
                test_code="LAB-KFT",
                test_name="Kidney Function Test (KFT / RFT with Electrolytes)",
                category="Liver & Kidney",
                description="Evaluates renal health including serum creatinine, blood urea nitrogen, uric acid, sodium, and potassium.",
                fasting_required=False,
                preparation_notes="Avoid heavy protein meals on the morning of test.",
                mrp=850.0,
                price=690.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_srl.id if lab_srl else 2,
                test_code="LAB-THYROID",
                test_name="Thyroid Profile Total (T3, T4, TSH)",
                category="Thyroid Care",
                description="Screens for hypothyroidism or hyperthyroidism and metabolic imbalances.",
                fasting_required=True,
                preparation_notes="Early morning fasting sample preferred before taking thyroid medications.",
                mrp=650.0,
                price=490.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_suraksha.id if lab_suraksha else 3,
                test_code="LAB-VIT-D",
                test_name="Vitamin D (25-Hydroxy) Level",
                category="Routine Blood Tests",
                description="Checks for vitamin D deficiency affecting bone density, fatigue, and immune health.",
                fasting_required=False,
                preparation_notes="No fasting required.",
                mrp=1400.0,
                price=1050.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_suraksha.id if lab_suraksha else 3,
                test_code="LAB-VIT-B12",
                test_name="Vitamin B12 (Cyanocobalamin) Test",
                category="Routine Blood Tests",
                description="Assesses active vitamin B12 in blood for tingling in hands/feet, memory issues, or anemia.",
                fasting_required=True,
                preparation_notes="8 hours fasting recommended.",
                mrp=1100.0,
                price=850.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            ),
            LabTest(
                lab_id=lab_suraksha.id if lab_suraksha else 3,
                test_code="LAB-FULL-BODY",
                test_name="Comprehensive Full Body Health Checkup (68 Tests)",
                category="Full Body Checkup",
                description="Master health checkup covering CBC, Lipid, Liver, Kidney, HbA1c, Thyroid, Urine, and Electrolytes.",
                fasting_required=True,
                preparation_notes="10-12 hours overnight fasting mandatory. Free home sample collection included.",
                mrp=2800.0,
                price=1799.0,
                turnaround_hours=24,
                home_collection=True,
                is_active=True
            )
        ]
        database.session.add_all(lab_tests)
        database.session.commit()

    # 11. Seed Demo Customer Address
    demo_patient = User.query.filter_by(email="patient@example.com").first()
    if demo_patient and Address.query.filter_by(user_id=demo_patient.id).count() == 0:
        addr1 = Address(
            user_id=demo_patient.id,
            label="Home",
            recipient_name="Arun Kumar",
            recipient_phone="9876543210",
            street_address="Flat 302, Green Valley Apartments, Near Panitanki More",
            locality="Sevoke Road",
            city="Siliguri",
            pincode="734001",
            landmark="Opposite Planet Mall",
            latitude=26.7360,
            longitude=88.4325,
            is_default=True
        )
        addr2 = Address(
            user_id=demo_patient.id,
            label="Office",
            recipient_name="Arun Kumar",
            recipient_phone="9876543210",
            street_address="Floor 4, Uttorayon Commercial Complex",
            locality="Matigara",
            city="Siliguri",
            pincode="734010",
            landmark="Near City Centre Mall",
            latitude=26.7145,
            longitude=88.3780,
            is_default=False
        )
        database.session.add_all([addr1, addr2])
        database.session.commit()

    # 12. Seed Demo Orders, Fulfilment Groups, and Event Timeline
    if demo_patient and Order.query.filter_by(user_id=demo_patient.id).count() == 0:
        prod1 = Product.query.filter_by(sku="MED-DOLO-650").first()
        prod2 = Product.query.filter_by(sku="MED-PAN-D").first()
        pharm1 = Pharmacy.query.filter_by(name="Apollo Pharmacy (Sevoke Road)").first()

        if prod1 and pharm1:
            demo_order = Order(
                order_number="MN-ORD-2026-1001",
                user_id=demo_patient.id,
                customer_name="Arun Kumar",
                customer_phone="9876543210",
                customer_email="patient@example.com",
                delivery_address_text="Flat 302, Green Valley Apartments, Near Panitanki More, Sevoke Road, Siliguri - 734001",
                delivery_locality="Sevoke Road",
                delivery_city="Siliguri",
                delivery_pincode="734001",
                delivery_lat=26.7360,
                delivery_lng=88.4325,
                requires_prescription=False,
                prescription_verified=True,
                status="DISPATCHED",
                subtotal=prod1.selling_price * 2,
                delivery_fee=30.0,
                tax_amount=round((prod1.selling_price * 2) * 0.05, 2),
                total_amount=round((prod1.selling_price * 2) + 30.0 + (prod1.selling_price * 2 * 0.05), 2),
                payment_status="SUCCESSFUL",
                payment_method="SIMULATED_UPI",
                estimated_delivery_time="Within 25 minutes",
                created_at=get_utc_now()
            )
            database.session.add(demo_order)
            database.session.commit()

            # Create Fulfilment Group
            fg = FulfilmentGroup(
                order_id=demo_order.id,
                pharmacy_id=pharm1.id,
                status="DISPATCHED",
                accepted_at=get_utc_now(),
                dispatched_at=get_utc_now()
            )
            database.session.add(fg)
            database.session.commit()

            # Create Order Item
            oi = OrderItem(
                order_id=demo_order.id,
                fulfilment_group_id=fg.id,
                product_id=prod1.id,
                pharmacy_id=pharm1.id,
                product_name=prod1.name,
                generic_name=prod1.generic_name,
                quantity=2,
                unit_price=prod1.selling_price,
                total_price=prod1.selling_price * 2,
                is_prescription_required=False
            )
            database.session.add(oi)

            # Create Delivery Assignment
            da = DeliveryAssignment(
                order_id=demo_order.id,
                rider_name="Bikram Thapa",
                rider_phone="+91 98320 54321",
                status="OUT_FOR_DELIVERY",
                pickup_address=pharm1.address,
                delivery_address=demo_order.delivery_address_text,
                current_lat=26.7340,
                current_lng=88.4310,
                assigned_at=get_utc_now(),
                picked_up_at=get_utc_now()
            )
            database.session.add(da)

            # Create Order Events
            events = [
                OrderEvent(
                    order_id=demo_order.id,
                    from_status=None,
                    to_status="PLACED",
                    event_type="ORDER_CREATED",
                    message="Order successfully placed by customer via Simulated UPI.",
                    created_at=get_utc_now()
                ),
                OrderEvent(
                    order_id=demo_order.id,
                    from_status="PLACED",
                    to_status="ACCEPTED",
                    event_type="PHARMACY_ACCEPTED",
                    message="Apollo Pharmacy (Sevoke Road) verified inventory and accepted order.",
                    created_at=get_utc_now()
                ),
                OrderEvent(
                    order_id=demo_order.id,
                    from_status="ACCEPTED",
                    to_status="DISPATCHED",
                    event_type="ORDER_DISPATCHED",
                    message="Medicine order packaged and picked up by Siliguri express rider Bikram Thapa.",
                    created_at=get_utc_now()
                )
            ]
            database.session.add_all(events)

            # Create Payment Record
            payment = Payment(
                order_id=demo_order.id,
                transaction_ref="TXN-SIM-SLG-8901",
                gateway="SIMULATED_UPI",
                amount=demo_order.total_amount,
                currency="INR",
                status="SUCCESSFUL",
                idempotency_key="IDEMP-MN-ORD-1001"
            )
            database.session.add(payment)

            # Seed Customer Notification
            notif = Notification(
                user_id=demo_patient.id,
                title="Order Dispatched!",
                message="Your medicine order MN-ORD-2026-1001 is on its way with rider Bikram Thapa.",
                category="order",
                link_url=f"/order/{demo_order.order_number}"
            )
            database.session.add(notif)
            database.session.commit()

        # Seed Customer Complaint Ticket (Sample)
        if Complaint.query.count() == 0:
            patient_user = User.query.filter_by(email="patient@example.com").first()
            if patient_user:
                demo_ticket = Complaint(
                    ticket_number="MN-TKT-2026-1042",
                    user_id=patient_user.id,
                    category="ORDER",
                    reference_id="MN-ORD-2026-1001",
                    subject="Delivery instructions for Sevoke Road drop",
                    description="Requesting delivery partner to call on mobile before reaching Panitanki More.",
                    status="RESOLVED",
                    admin_notes="Notified delivery partner Bikram Thapa. Customer request confirmed.",
                    resolved_at=get_utc_now(),
                    created_at=get_utc_now()
                )
                database.session.add(demo_ticket)
                database.session.commit()

        # Seed Audit Log (Sample)
        if AuditLog.query.count() == 0:
            admin_user = User.query.filter_by(role="admin").first()
            sample_log = AuditLog(
                user_id=admin_user.id if admin_user else None,
                action="PROVIDER_VERIFICATION",
                target_type="Doctor",
                target_id="1",
                ip_address="127.0.0.1",
                details_json='{"provider_name": "Dr. Ananya Sharma", "status": "VERIFIED", "council": "West Bengal Medical Council"}',
                created_at=get_utc_now()
            )
            database.session.add(sample_log)
            database.session.commit()

        # 12. Seed My Health Hub Ecosystem Sample Data (Patient Health Profile, Family, Reports, Schedules, Consultations)
        patient_user = User.query.filter_by(email="patient@example.com").first()
        if patient_user and PatientHealthProfile.query.filter_by(user_id=patient_user.id).count() == 0:
            from datetime import date
            demo_profile = PatientHealthProfile(
                user_id=patient_user.id,
                date_of_birth=date(1992, 6, 15),
                gender="Male",
                blood_group="B+ (Positive)",
                height_cm=175.0,
                weight_kg=72.0,
                allergies_json=json.dumps(["Penicillin", "Dust Mites"]),
                chronic_conditions_json=json.dumps(["Mild Hypertension"]),
                past_surgeries="Appendectomy (2018)",
                family_medical_history="Paternal history of Type 2 Diabetes",
                current_medications="Telmisartan 40mg (Daily)",
                emergency_contact_name="Suman Kumar",
                emergency_contact_phone="+91 98320 11000",
                emergency_contact_relation="Brother",
                lifestyle_notes="Non-smoker, 30 min morning walks, low-sodium diet."
            )
            database.session.add(demo_profile)
            database.session.commit()

            # Seed Family Members
            fam1 = FamilyMember(
                primary_user_id=patient_user.id,
                name="Suman Kumar",
                relationship="Brother",
                gender="Male",
                date_of_birth=date(1995, 8, 20),
                blood_group="B+ (Positive)",
                allergies_json=json.dumps([]),
                chronic_conditions_json=json.dumps([]),
                emergency_phone="+91 98320 11000",
                notes="Younger brother, contact for emergency assistance."
            )
            fam2 = FamilyMember(
                primary_user_id=patient_user.id,
                name="Meera Kumar",
                relationship="Mother",
                gender="Female",
                date_of_birth=date(1964, 3, 10),
                blood_group="O+ (Positive)",
                allergies_json=json.dumps(["Sulfa drugs"]),
                chronic_conditions_json=json.dumps(["Type 2 Diabetes Mellitus", "Osteoarthritis"]),
                emergency_phone="+91 98320 22000",
                notes="Requires routine HbA1c screening and daily blood sugar monitoring."
            )
            database.session.add_all([fam1, fam2])
            database.session.commit()

            # Seed Family Permissions
            p1 = FamilyAccessPermission(
                family_member_id=fam1.id,
                granted_by_user_id=patient_user.id,
                can_view_records=True,
                can_upload_reports=True,
                can_book_appointments=True,
                can_manage_medicines=True,
                consent_status="ACTIVE",
                consent_notes="Authorized by primary family account holder."
            )
            p2 = FamilyAccessPermission(
                family_member_id=fam2.id,
                granted_by_user_id=patient_user.id,
                can_view_records=True,
                can_upload_reports=True,
                can_book_appointments=True,
                can_manage_medicines=True,
                consent_status="ACTIVE",
                consent_notes="Full health guardian access granted."
            )
            database.session.add_all([p1, p2])
            database.session.commit()

            # Seed Sample Medical Report with Results
            sample_report = MedicalReport(
                user_id=patient_user.id,
                report_title="Comprehensive Health & Lipid Profile",
                report_type="Biochemistry & Lipid Profile",
                report_date=date(2026, 10, 15),
                laboratory_name="NBMCH Diagnostics & Research Centre, Siliguri",
                file_path="instance/uploads/medical_reports/sample_report_arun.pdf",
                file_name="sample_report_arun.pdf",
                file_type="pdf",
                file_size_bytes=248000,
                extracted_text="Complete Blood Count, Fasting Blood Sugar, Lipid Profile Report. Patient: Arun Kumar. Hemoglobin: 13.8 g/dL, Fasting Sugar: 98 mg/dL, Total Cholesterol: 215 mg/dL, Serum Creatinine: 0.9 mg/dL.",
                ai_summary="Diagnostic panel demonstrates normal glycemic control and healthy kidney filtration. Total cholesterol is mildly elevated at 215 mg/dL. All blood cell counts are within standard clinical thresholds.",
                ai_interpretation="Total Cholesterol is mildly above the recommended 200 mg/dL ceiling. Fasting glucose (98 mg/dL) and Serum Creatinine (0.9 mg/dL) are optimal. Please discuss lifestyle adjustments and dietary fiber with your physician.",
                abnormal_count=1,
                total_tests_count=6,
                ocr_engine_used="PyMuPDF",
                status="PROCESSED"
            )
            database.session.add(sample_report)
            database.session.commit()

            r1 = MedicalReportResult(
                report_id=sample_report.id,
                test_name="Hemoglobin (Hb)",
                test_category="Hematology",
                measured_value=13.8,
                value_text="13.8",
                unit="g/dL",
                reference_min=13.0,
                reference_max=17.0,
                reference_text="13.0 - 17.0 g/dL",
                status="NORMAL",
                terminology_explanation="The oxygen-carrying protein in red blood cells.",
                clinical_note="Optimal oxygen carrying capacity."
            )
            r2 = MedicalReportResult(
                report_id=sample_report.id,
                test_name="Fasting Blood Glucose",
                test_category="Biochemistry",
                measured_value=98.0,
                value_text="98",
                unit="mg/dL",
                reference_min=70.0,
                reference_max=100.0,
                reference_text="70 - 100 mg/dL",
                status="NORMAL",
                terminology_explanation="Blood sugar concentration measured after an overnight fast.",
                clinical_note="Normal fasting glycemic range."
            )
            r3 = MedicalReportResult(
                report_id=sample_report.id,
                test_name="Total Cholesterol",
                test_category="Lipid Profile",
                measured_value=215.0,
                value_text="215",
                unit="mg/dL",
                reference_min=125.0,
                reference_max=200.0,
                reference_text="125 - 200 mg/dL",
                status="HIGH",
                terminology_explanation="Total amount of cholesterol found in your bloodstream.",
                clinical_note="Borderline high. Recommend low-saturated fat nutrition and cardio exercise."
            )
            r4 = MedicalReportResult(
                report_id=sample_report.id,
                test_name="Serum Creatinine",
                test_category="Renal Function",
                measured_value=0.9,
                value_text="0.9",
                unit="mg/dL",
                reference_min=0.7,
                reference_max=1.3,
                reference_text="0.7 - 1.3 mg/dL",
                status="NORMAL",
                terminology_explanation="Waste byproduct filtered by kidneys, measuring renal filtration efficiency.",
                clinical_note="Normal kidney filtration."
            )
            r5 = MedicalReportResult(
                report_id=sample_report.id,
                test_name="White Blood Cell Count (WBC)",
                test_category="Hematology",
                measured_value=7200.0,
                value_text="7200",
                unit="/cumm",
                reference_min=4000.0,
                reference_max=11000.0,
                reference_text="4000 - 11000 /cumm",
                status="NORMAL",
                terminology_explanation="Immune system cells that defend against infections.",
                clinical_note="No signs of acute infection or inflammatory elevation."
            )
            r6 = MedicalReportResult(
                report_id=sample_report.id,
                test_name="Platelet Count",
                test_category="Hematology",
                measured_value=2.4,
                value_text="2.4",
                unit="Lakhs/cumm",
                reference_min=1.5,
                reference_max=4.5,
                reference_text="1.5 - 4.5 Lakhs/cumm",
                status="NORMAL",
                terminology_explanation="Blood cells crucial for proper clotting and healing.",
                clinical_note="Adequate clotting reserve."
            )
            database.session.add_all([r1, r2, r3, r4, r5, r6])
            database.session.commit()

            # Seed Medicine Schedules
            sched1 = MedicineSchedule(
                user_id=patient_user.id,
                medicine_name="Telma 40 Tablet",
                dosage="1 Tablet (40mg)",
                instructions="Take once daily after morning breakfast",
                start_date=date(2026, 10, 1),
                end_date=date(2026, 12, 31),
                schedule_morning=True,
                morning_time="08:30",
                schedule_afternoon=False,
                schedule_night=False,
                total_quantity=30,
                remaining_quantity=22,
                refill_threshold=7,
                is_active=True
            )
            sched2 = MedicineSchedule(
                user_id=patient_user.id,
                family_member_id=fam2.id,
                medicine_name="Glycomet-GP 2 Tablet",
                dosage="1 Tablet (500mg SR)",
                instructions="Take with morning meal as prescribed by endocrinologist",
                start_date=date(2026, 9, 15),
                end_date=date(2026, 12, 15),
                schedule_morning=True,
                morning_time="09:00",
                schedule_afternoon=False,
                schedule_night=True,
                night_time="20:30",
                total_quantity=60,
                remaining_quantity=38,
                refill_threshold=10,
                is_active=True
            )
            database.session.add_all([sched1, sched2])
            database.session.commit()

            # Seed Today's Dose Logs
            today_date = date.today()
            dose1 = MedicineDoseLog(
                schedule_id=sched1.id,
                dose_date=today_date,
                time_of_day="morning",
                scheduled_time="08:30",
                status="TAKEN",
                taken_at=get_utc_now(),
                notes="Taken with water after oatmeal breakfast."
            )
            dose2 = MedicineDoseLog(
                schedule_id=sched2.id,
                dose_date=today_date,
                time_of_day="morning",
                scheduled_time="09:00",
                status="TAKEN",
                taken_at=get_utc_now(),
                notes="Administered with morning tea."
            )
            dose3 = MedicineDoseLog(
                schedule_id=sched2.id,
                dose_date=today_date,
                time_of_day="night",
                scheduled_time="20:30",
                status="PENDING",
                notes=None
            )
            database.session.add_all([dose1, dose2, dose3])
            database.session.commit()

            # Seed Video Consultation Session
            doc1 = Doctor.query.filter_by(specialty="General Physician").first()
            if doc1:
                from datetime import timedelta
                vid_session = ConsultationSession(
                    room_id="siliguri-room-consult-demo-2026",
                    doctor_id=doc1.id,
                    patient_user_id=patient_user.id,
                    title="Telehealth Follow-up & Blood Pressure Review",
                    scheduled_time=datetime.now() + timedelta(hours=2),
                    status="SCHEDULED",
                    consultation_notes="Routine 3-month hypertension checkup and review of lipid profile report.",
                    created_at=get_utc_now()
                )
                database.session.add(vid_session)
                database.session.commit()

    # Seed Notification Preferences cleanly for users lacking one
    try:
        users_all = User.query.all()
        now_utc = get_utc_now()
        for u in users_all:
            if not NotificationPreference.query.filter_by(user_id=u.id).first():
                database.session.add(NotificationPreference(
                    user_id=u.id,
                    whatsapp_enabled=True,
                    sms_enabled=True,
                    in_app_enabled=True,
                    sms_fallback_enabled=True,
                    appointment_reminders=True,
                    medicine_reminders=True,
                    order_updates=True,
                    report_updates=True,
                    verified_phone=u.phone,
                    consent_given=True,
                    consent_source="seeded_demo_opt_in",
                    consent_timestamp=now_utc
                ))
        database.session.commit()
    except Exception:
        database.session.rollback()

# -----------------------------------------------------------------------------
# Standalone Model Diagnostics Runner
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    import sys
    sys.modules.setdefault('models', sys.modules[__name__])
    print("=" * 65)
    print(" MediNear AI 3.0 — Comprehensive Super App Database Diagnostics")
    print("=" * 65)
    try:
        from app import app
        with app.app_context():
            print(f" [+] Registered Users:         {User.query.count()}")
            print(f" [+] Siliguri Doctors:         {Doctor.query.count()}")
            print(f" [+] Siliguri Hospitals:       {Hospital.query.count()}")
            print(f" [+] Siliguri Pharmacies:      {Pharmacy.query.count()}")
            print(f" [+] Medicine Products:        {Product.query.count()}")
            print(f" [+] Pharmacy Stock Records:   {PharmacyInventory.query.count()}")
            print(f" [+] Diagnostic Laboratories:  {Laboratory.query.count()}")
            print(f" [+] Diagnostic Tests Menu:    {LabTest.query.count()}")
            print(f" [+] Total Orders:             {Order.query.count()}")
            print(f" [+] Doctor Appointments:      {Appointment.query.count()}")
            print("\n [SUCCESS] All MediNear AI 3.0 database models compiled and verified.")
    except Exception as e:
        print(f" [ERROR] Could not inspect database models: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
