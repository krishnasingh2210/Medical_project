"""
MediNear AI 3.0 — Hyperlocal Healthcare Super App (Siliguri Region)
Flask Application Entry Point with SQLite & Quick-Commerce Architecture
"""

import os
import re
import json
import uuid
import random
import hashlib
import hmac
import urllib.request
from datetime import datetime, date, timezone, timedelta
from functools import wraps

from dotenv import load_dotenv
load_dotenv()

from flask import (
    Flask, render_template, request, jsonify, redirect,
    url_for, flash, session, abort, send_file
)
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename
from werkzeug.middleware.proxy_fix import ProxyFix

from config import configure_app
from extensions import csrf, limiter, migrate, socketio
from models import (
    db, User, Doctor, Hospital, Pharmacy, MedicineInventory, Product, PharmacyInventory,
    Cart, CartItem, Prescription, Order, OrderItem, FulfilmentGroup, DeliveryAssignment,
    OrderEvent, Payment, PaymentEvent, Laboratory, LabTest, LabBooking, Notification,
    AuditLog, Complaint, Favorite, log_audit_event, Appointment, Address, seed_database,
    ensure_schema_migrations,
    calculate_haversine_distance, SILIGURI_DEFAULT_COORDS, SILIGURI_LOCALITIES, get_utc_now,
    PatientHealthProfile, FamilyMember, FamilyAccessPermission, MedicalReport,
    MedicalReportResult, MedicineSchedule, MedicineDoseLog, ConsultationSession,
    ConsultationParticipant, HealthChatHistory, ScannedPrescription, ScannedMedicineItem,
    HealthTimelineEvent, HealthMeasurement, WellnessDailyLog, PreventiveScreening,
    EmergencySOSLog, EmergencyContact,
    NotificationPreference, NotificationEvent, MessageLog, NotificationTemplate
)
from services.companion_service import process_companion_chat, build_patient_health_context
from services.report_analyzer_service import (
    process_report_upload, get_historical_biomarker_trends,
    reanalyze_report_by_id, delete_report_by_id
)
from services.reminder_service import sync_daily_doses_for_user, record_dose_action, convert_prescription_to_schedule, init_scheduler
from services.video_service import (
    create_consultation_session, verify_room_access, record_participant_presence,
    end_consultation_session, push_http_signal, poll_http_signals,
    register_socketio_events, DEFAULT_ICE_SERVERS
)
from services.prescription_ocr_service import process_prescription_upload, sync_prescription_to_reminders
from services.timeline_service import get_patient_health_timeline, log_health_vital, compare_medical_reports
from services.sos_service import (
    trigger_emergency_sos, get_emergency_medical_card,
    list_emergency_contacts, add_emergency_contact, update_emergency_contact, delete_emergency_contact
)
from services.wellness_service import get_or_create_today_wellness, update_wellness_log, get_user_preventive_screenings, mark_screening_completed
from services.doctor_matcher_service import match_doctors_smart
from services.razorpay_service import (
    get_razorpay_credentials, is_test_key,
    create_razorpay_checkout_order, verify_razorpay_payment,
    handle_razorpay_failure_or_cancel, process_razorpay_webhook
)
from services.notification_service import (
    ensure_default_templates, get_or_create_preference,
    dispatch_notification_event, retry_failed_log, EVENT_CATALOG
)
from services.whatsapp_service import (
    verify_whatsapp_webhook_signature, normalize_phone,
    mask_phone, get_whatsapp_config
)
from services.sms_service import get_sms_config, verify_sms_webhook_signature
from services.email_service import get_email_config, send_email_notification
from services.security_service import (
    apply_security_headers, is_safe_redirect_url,
    validate_uploaded_file, resolve_safe_instance_path,
    can_access_prescription, can_access_medical_report,
    is_account_locked, record_failed_login, clear_login_failures,
    generate_password_reset_token, verify_password_reset_token,
)

from ai_triage import (
    analyze_symptoms, find_matching_doctors, find_matching_products, find_matching_lab_tests,
    process_unified_healthcare_query, detect_user_intent, extract_siliguri_locality
)

# -----------------------------------------------------------------------------
# Application Configuration & Security
# -----------------------------------------------------------------------------
app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
configure_app(app)

UPLOAD_FOLDER = app.config["UPLOAD_FOLDER"]
ALLOWED_EXTENSIONS = app.config["ALLOWED_EXTENSIONS"]

# Initialize SQLAlchemy, Flask-Migrate, CSRF Protection & Rate Limiter
db.init_app(app)
migrate.init_app(app, db)
csrf.init_app(app)
limiter.init_app(app)

# Initialize Flask-SocketIO with environment-aware CORS policy
socketio.init_app(app, cors_allowed_origins=app.config["CORS_ALLOWED_ORIGINS"], async_mode="threading")
register_socketio_events(socketio)


@app.after_request
def add_security_headers(response):
    return apply_security_headers(response)


# -----------------------------------------------------------------------------
# Database Initialization & Conditional Demo Seeding on Startup
# -----------------------------------------------------------------------------
with app.app_context():
    ensure_schema_migrations(db)
    if app.config.get("AUTO_SEED_DEMO"):
        seed_database(db)
    ensure_default_templates()
    # In multi-worker Gunicorn, only run scheduler if explicitly enabled or single non-prod process
    run_scheduler_flag = os.environ.get("RUN_SCHEDULER")
    if (run_scheduler_flag is None and not app.config.get("IS_PRODUCTION")) or (
        run_scheduler_flag and run_scheduler_flag.strip().lower() in ("1", "true", "yes")
    ):
        init_scheduler(app)

# -----------------------------------------------------------------------------
# Context Processors & Auth Helpers
# -----------------------------------------------------------------------------
@app.context_processor
def inject_context():
    """Injects current_user, active cart, and notifications across templates."""
    user_id = session.get("user_id")
    current_user = db.session.get(User, user_id) if user_id else None

    # Calculate cart count and subtotal
    cart_count = 0
    cart_subtotal = 0.0
    if user_id:
        cart = Cart.query.filter_by(user_id=user_id).first()
    else:
        cart_session_id = session.get("cart_session_id")
        cart = Cart.query.filter_by(session_id=cart_session_id).first() if cart_session_id else None

    if cart:
        cart_count = cart.total_items
        cart_subtotal = cart.subtotal

    unread_notifs = 0
    if user_id:
        unread_notifs = Notification.query.filter_by(user_id=user_id, is_read=False).count()

    active_order = None
    if user_id:
        active_order = Order.query.filter(
            Order.user_id == user_id,
            Order.status.in_(['PLACED', 'PENDING_VERIFICATION', 'ACCEPTED', 'PREPARING', 'READY_FOR_PICKUP', 'DISPATCHED'])
        ).order_by(Order.created_at.desc()).first()

    return {
        "get_utc_now": get_utc_now,
        "current_user": current_user,
        "logged_in": current_user is not None,
        "user_role": session.get("user_role", "guest"),
        "cart_count": cart_count,
        "cart_subtotal": cart_subtotal,
        "unread_notifications_count": unread_notifs,
        "active_order": active_order,
        "siliguri_coords": SILIGURI_DEFAULT_COORDS,
        "siliguri_localities": SILIGURI_LOCALITIES,
        "radius_options": [2, 5, 10, 20],
        "selected_radius": 10,
        "selected_locality": "Sevoke Road",
        "user_lat": SILIGURI_DEFAULT_COORDS["lat"],
        "user_lng": SILIGURI_DEFAULT_COORDS["lng"]
    }

def login_required(f):
    """Decorator to protect routes requiring authenticated patient or user."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "UNAUTHORIZED", "message": "Sign-in required to access health records."}), 401
            flash("Please sign in to access your patient dashboard and bookings.", "info")
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Decorator to protect healthcare moderation and administrative consoles."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "UNAUTHORIZED", "message": "Administrator authentication required."}), 403
            flash("Administrator authentication required.", "warning")
            return redirect(url_for("login", next=request.path))
        if session.get("user_role") != "admin":
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"success": False, "error": "FORBIDDEN", "message": "Access restricted. Administrator privileges required."}), 403
            flash("Access restricted. Administrator privileges required.", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated_function


def pharmacy_required(f):
    """Decorator to protect pharmacy partner console."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Pharmacy staff sign-in required.", "warning")
            return redirect(url_for("login", next=request.path))
        if session.get("user_role") not in ["pharmacy_staff", "admin"]:
            flash("Access restricted to authorized pharmacy personnel.", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated_function

def delivery_required(f):
    """Decorator to protect delivery partner console."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Delivery partner sign-in required.", "warning")
            return redirect(url_for("login", next=request.path))
        if session.get("user_role") not in ["delivery_operator", "admin"]:
            flash("Access restricted to authorized delivery operators.", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated_function

def provider_required(f):
    """Decorator to protect healthcare provider console."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Healthcare provider sign-in required.", "warning")
            return redirect(url_for("login", next=request.path))
        if session.get("user_role") not in ["healthcare_provider", "admin"]:
            flash("Access restricted to authorized healthcare providers.", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated_function

def get_or_create_cart():
    """Retrieves or creates persistent database cart for user or guest session."""
    user_id = session.get("user_id")
    if user_id:
        cart = Cart.query.filter_by(user_id=user_id).first()
        if not cart:
            cart = Cart(user_id=user_id)
            db.session.add(cart)
            db.session.commit()
        return cart

    cart_session_id = session.get("cart_session_id")
    if not cart_session_id:
        cart_session_id = str(uuid.uuid4())
        session["cart_session_id"] = cart_session_id

    cart = Cart.query.filter_by(session_id=cart_session_id).first()
    if not cart:
        cart = Cart(session_id=cart_session_id)
        db.session.add(cart)
        db.session.commit()
    return cart

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# -----------------------------------------------------------------------------
# Deployment & Health Check Route
# -----------------------------------------------------------------------------
@app.route("/health")
def health_check():
    """Health check endpoint for deployment monitoring and uptime verification."""
    try:
        db.session.execute(db.text("SELECT 1"))
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {str(e)}"

    return jsonify({
        "status": "healthy" if db_status == "connected" else "unhealthy",
        "service": "MediNear AI 3.0 Healthcare Super App (Siliguri Region)",
        "city": "Siliguri, West Bengal",
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "3.0.0"
    }), (200 if db_status == "connected" else 503)

# -----------------------------------------------------------------------------
# Siliguri Location Detection & Reverse Geocoding API Endpoints
# -----------------------------------------------------------------------------
@app.route("/api/localities")
def api_localities():
    """Returns the registry of Siliguri localities, coordinates, and radius options."""
    return jsonify({
        "success": True,
        "city": "Siliguri",
        "state": "West Bengal",
        "country": "India",
        "default_coords": SILIGURI_DEFAULT_COORDS,
        "radius_options": [2, 5, 10, 20],
        "localities": SILIGURI_LOCALITIES
    })

@app.route("/api/reverse-geocode")
def api_reverse_geocode():
    """Reverse geocodes coordinates into a Siliguri locality."""
    lat_val = request.args.get("lat")
    lng_val = request.args.get("lng")

    try:
        lat = float(lat_val)
        lng = float(lng_val)
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "Invalid coordinates provided."}), 400

    closest_locality = None
    min_dist = float("inf")
    for loc in SILIGURI_LOCALITIES:
        dist = calculate_haversine_distance(lat, lng, loc["lat"], loc["lng"])
        if dist is not None and dist < min_dist:
            min_dist = dist
            closest_locality = loc

    center_dist = calculate_haversine_distance(lat, lng, SILIGURI_DEFAULT_COORDS["lat"], SILIGURI_DEFAULT_COORDS["lng"])
    is_siliguri_region = (center_dist is not None and center_dist <= 35.0)

    locality_name = closest_locality["name"] if closest_locality else "Sevoke Road"
    address_label = f"Siliguri ({lat:.5f}, {lng:.5f})"

    try:
        url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lng}&zoom=16&addressdetails=1"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "MediNearAI-Healthcare/3.0 (Siliguri Project; Academic Major Project)"}
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            addr = data.get("address", {})
            road = addr.get("road")
            house_number = addr.get("house_number")
            neighbourhood = addr.get("neighbourhood") or addr.get("suburb") or addr.get("residential")
            address_parts = []
            if house_number:
                address_parts.append(house_number)
            if road:
                address_parts.append(road)
            if neighbourhood and neighbourhood.lower() not in (part.lower() for part in address_parts):
                address_parts.append(neighbourhood)

            if address_parts and is_siliguri_region:
                address_label = f"{', '.join(address_parts)}, Siliguri"
            elif data.get("display_name"):
                address_label = data["display_name"]
    except Exception:
        pass

    return jsonify({
        "success": True,
        "city": "Siliguri",
        "locality": locality_name,
        "address": address_label,
        "display_name": address_label,
        "latitude": lat,
        "longitude": lng,
        "distance_to_center_km": center_dist,
        "is_siliguri_region": is_siliguri_region
    })

# -----------------------------------------------------------------------------
# UNIVERSAL SEARCH & QUICK SUGGESTIONS ENGINE (MediNear AI 4.0)
# -----------------------------------------------------------------------------
@app.route("/api/search/universal")
def api_universal_search():
    """
    Universal Search Across All Healthcare Verticals:
    - Medicines (Brand, Generic Salt, Category)
    - Doctors & Specialists (Specialty, Name, Clinic, Locality)
    - Diagnostic Lab Tests (Test Name, Category, Accredited Labs)
    - Hospitals & Emergency Care (Hospital Name, 24x7 Trauma)
    Typo-tolerant with Siliguri location context.
    """
    q = (request.args.get("q") or request.args.get("query") or "").strip()
    locality = (request.args.get("locality") or "").strip()
    user_lat = request.args.get("lat")
    user_lng = request.args.get("lng")
    limit = int(request.args.get("limit", 6))

    try:
        user_lat = float(user_lat) if user_lat is not None and user_lat != "" else None
        user_lng = float(user_lng) if user_lng is not None and user_lng != "" else None
    except (ValueError, TypeError):
        user_lat, user_lng = None, None

    if not q:
        # Return popular initial suggestions in Siliguri
        pop_products = Product.query.filter_by(is_active=True).limit(4).all()
        pop_doctors = Doctor.query.filter_by(verification_status=True).limit(3).all()
        pop_tests = LabTest.query.filter_by(is_active=True).limit(3).all()
        return jsonify({
            "success": True,
            "query": "",
            "total_results": len(pop_products) + len(pop_doctors) + len(pop_tests),
            "products": [p.to_dict() for p in pop_products],
            "medicines": [p.to_dict() for p in pop_products],
            "doctors": [d.to_dict(user_lat, user_lng) for d in pop_doctors],
            "lab_tests": [t.to_dict() for t in pop_tests],
            "hospitals": []
        })

    # Check if query mentions a Siliguri locality
    extracted_loc = extract_siliguri_locality(q)
    active_loc = locality or extracted_loc

    # 1. Product Search
    clean_q = q.lower()
    product_matches = Product.query.filter(
        Product.is_active == True,
        (
            Product.name.ilike(f"%{q}%") |
            Product.generic_name.ilike(f"%{q}%") |
            Product.brand.ilike(f"%{q}%") |
            Product.category.ilike(f"%{q}%")
        )
    ).limit(limit).all()

    # 2. Doctor Search
    doctor_query = Doctor.query.filter(
        Doctor.verification_status == True,
        (
            Doctor.name.ilike(f"%{q}%") |
            Doctor.specialty.ilike(f"%{q}%") |
            Doctor.clinic_name.ilike(f"%{q}%") |
            Doctor.clinic_address.ilike(f"%{q}%")
        )
    )
    if active_loc and active_loc != "Siliguri":
        loc_docs = doctor_query.filter(Doctor.locality.ilike(f"%{active_loc}%")).all()
        doctor_matches = loc_docs if loc_docs else doctor_query.limit(limit).all()
    else:
        doctor_matches = doctor_query.limit(limit).all()

    # 3. Diagnostic Tests Search
    test_matches = LabTest.query.filter(
        LabTest.is_active == True,
        (
            LabTest.test_name.ilike(f"%{q}%") |
            LabTest.category.ilike(f"%{q}%") |
            LabTest.test_code.ilike(f"%{q}%") |
            LabTest.description.ilike(f"%{q}%")
        )
    ).limit(limit).all()

    # 4. Hospital Search
    hospital_matches = Hospital.query.filter(
        Hospital.verification_status == True,
        (
            Hospital.name.ilike(f"%{q}%") |
            Hospital.category.ilike(f"%{q}%") |
            Hospital.locality.ilike(f"%{q}%") |
            Hospital.services_str.ilike(f"%{q}%")
        )
    ).limit(limit).all()

    # Distance sorting if coordinates provided
    sorted_doctors = [d.to_dict(user_lat, user_lng) for d in doctor_matches]
    if user_lat and user_lng:
        sorted_doctors.sort(key=lambda d: d.get("distance_km") or 999.0)

    return jsonify({
        "success": True,
        "query": q,
        "detected_locality": active_loc,
        "total_results": len(product_matches) + len(doctor_matches) + len(test_matches) + len(hospital_matches),
        "products": [p.to_dict() for p in product_matches],
        "medicines": [p.to_dict() for p in product_matches],
        "doctors": sorted_doctors,
        "lab_tests": [t.to_dict() for t in test_matches],
        "hospitals": [h.to_dict(user_lat, user_lng) for h in hospital_matches]
    })

# -----------------------------------------------------------------------------
# QUICK-COMMERCE MEDICINE CATALOGUE & SEARCH ENGINE
# -----------------------------------------------------------------------------
@app.route("/medicines")
def medicines():
    """Medicine catalogue browse page with quick-commerce filters, search, and categories."""
    category = request.args.get("category", "")
    query = request.args.get("query", "").strip()
    sort_by = request.args.get("sort", "popular")
    prescription_only = request.args.get("rx") == "1"
    in_stock_only = request.args.get("in_stock") == "1"

    prod_query = Product.query.filter_by(is_active=True)

    if category:
        prod_query = prod_query.filter(Product.category.ilike(f"%{category}%"))

    if query:
        search_filter = (
            Product.name.ilike(f"%{query}%") |
            Product.generic_name.ilike(f"%{query}%") |
            Product.brand.ilike(f"%{query}%") |
            Product.category.ilike(f"%{query}%")
        )
        prod_query = prod_query.filter(search_filter)

    if prescription_only:
        prod_query = prod_query.filter_by(is_prescription_required=True)

    if sort_by == "price_asc":
        prod_query = prod_query.order_by(Product.selling_price.asc())
    elif sort_by == "price_desc":
        prod_query = prod_query.order_by(Product.selling_price.desc())
    elif sort_by == "discount":
        prod_query = prod_query.order_by(Product.discount_percent.desc())
    else:
        prod_query = prod_query.order_by(Product.id.asc())

    all_products = prod_query.all()

    if in_stock_only:
        all_products = [p for p in all_products if p.is_in_stock]

    categories = [
        "Fever & Pain Relief",
        "Antibiotics & Anti-Infectives",
        "Diabetes Care",
        "Cardiac & Blood Pressure",
        "Digestive & Acidity",
        "Respiratory, Cough & Allergy",
        "Skin & Antiseptics",
        "Vitamins & Supplements",
        "First Aid & Devices"
    ]

    return render_template(
        "medicines.html",
        active_page="medicines",
        products=all_products,
        categories=categories,
        selected_category=category,
        search_query=query,
        sort_by=sort_by,
        prescription_only=prescription_only,
        in_stock_only=in_stock_only,
        total_count=len(all_products)
    )

@app.route("/medicine/<int:product_id>")
def medicine_details(product_id):
    """Detailed view for a medicine product showing participating Siliguri pharmacies."""
    product = db.session.get(Product, product_id)
    if not product:
        abort(404)

    user_lat = request.args.get("lat")
    user_lng = request.args.get("lng")
    try:
        user_lat = float(user_lat) if user_lat else None
        user_lng = float(user_lng) if user_lng else None
    except (TypeError, ValueError):
        user_lat, user_lng = None, None

    # Fetch participating pharmacies that have this product in stock
    pharmacy_stocks = []
    for inv in product.inventories:
        if inv.pharmacy and inv.pharmacy.is_active:
            dist = calculate_haversine_distance(user_lat, user_lng, inv.pharmacy.latitude, inv.pharmacy.longitude)
            dist_km = dist if dist is not None else inv.pharmacy.distance_km
            pharmacy_stocks.append({
                "pharmacy": inv.pharmacy,
                "inventory": inv,
                "distance_km": dist_km,
                "available_stock": inv.available_stock,
                "unit_price": inv.unit_price,
                "is_available": inv.available_stock > 0
            })

    pharmacy_stocks.sort(key=lambda x: (not x["is_available"], x["distance_km"] or 99))

    related_products = Product.query.filter(
        Product.category == product.category,
        Product.id != product.id,
        Product.is_active == True
    ).limit(4).all()

    return render_template(
        "medicine_details.html",
        active_page="medicines",
        product=product,
        pharmacy_stocks=pharmacy_stocks,
        related_products=related_products
    )

@app.route("/api/medicines")
def api_medicines():
    """JSON API endpoint for quick medicine search with stock status."""
    query = request.args.get("query", "").strip()
    category = request.args.get("category", "").strip()
    limit = int(request.args.get("limit", 20))

    prod_query = Product.query.filter_by(is_active=True)
    if category:
        prod_query = prod_query.filter(Product.category.ilike(f"%{category}%"))
    if query:
        search_filter = (
            Product.name.ilike(f"%{query}%") |
            Product.generic_name.ilike(f"%{query}%") |
            Product.brand.ilike(f"%{query}%")
        )
        prod_query = prod_query.filter(search_filter)

    products = prod_query.limit(limit).all()
    return jsonify({
        "success": True,
        "count": len(products),
        "products": [p.to_dict() for p in products]
    })

# -----------------------------------------------------------------------------
# CART & CHECKOUT ENGINE
# -----------------------------------------------------------------------------
@app.route("/cart")
def cart_view():
    """Customer cart review page."""
    cart = get_or_create_cart()
    user_addresses = []
    if "user_id" in session:
        user_addresses = Address.query.filter_by(user_id=session["user_id"]).all()

    return render_template(
        "cart.html",
        active_page="cart",
        cart=cart,
        addresses=user_addresses
    )

@app.route("/api/cart")
def api_get_cart():
    """Returns active cart contents, subtotal, and prescription requirement."""
    cart = get_or_create_cart()
    return jsonify({
        "success": True,
        "cart": cart.to_dict(),
        "total_items": cart.total_items,
        "subtotal": cart.subtotal,
        "requires_prescription": cart.requires_prescription
    })

@app.route("/api/cart/add", methods=["POST"])
def api_cart_add():
    """Adds product to cart from a specific participating pharmacy with server-side stock check."""
    data = request.get_json() or {}
    product_id = data.get("product_id")
    pharmacy_id = data.get("pharmacy_id")
    try:
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "Invalid quantity."}), 400

    if quantity <= 0:
        return jsonify({"success": False, "message": "Quantity must be at least 1."}), 400

    if not product_id:
        return jsonify({"success": False, "message": "Product ID is required."}), 400

    product = db.session.get(Product, product_id)
    if not product or not product.is_active:
        return jsonify({"success": False, "message": "Product not found or inactive."}), 404

    # If pharmacy not specified, pick the closest or top stocking pharmacy in Siliguri
    if not pharmacy_id:
        best_inv = PharmacyInventory.query.filter_by(product_id=product.id, is_available=True).order_by(
            PharmacyInventory.stock_quantity.desc()
        ).first()
        if not best_inv or best_inv.available_stock <= 0:
            return jsonify({"success": False, "message": "This medicine is currently out of stock across Siliguri."}), 409
        pharmacy_id = best_inv.pharmacy_id
        unit_price = best_inv.unit_price
        available_stock = best_inv.available_stock
    else:
        inv = PharmacyInventory.query.filter_by(pharmacy_id=pharmacy_id, product_id=product.id).first()
        if not inv or inv.available_stock <= 0:
            return jsonify({"success": False, "message": "Selected pharmacy has no stock for this product."}), 409
        unit_price = inv.unit_price
        available_stock = inv.available_stock

    cart = get_or_create_cart()
    cart_item = CartItem.query.filter_by(
        cart_id=cart.id, product_id=product.id, pharmacy_id=pharmacy_id
    ).first()

    if cart_item:
        new_qty = cart_item.quantity + quantity
        if new_qty > available_stock:
            return jsonify({
                "success": False,
                "message": f"Only {available_stock} units available at this pharmacy."
            }), 409
        cart_item.quantity = new_qty
    else:
        if quantity > available_stock:
            return jsonify({
                "success": False,
                "message": f"Only {available_stock} units available at this pharmacy."
            }), 409
        cart_item = CartItem(
            cart_id=cart.id,
            product_id=product.id,
            pharmacy_id=pharmacy_id,
            quantity=quantity,
            unit_price=unit_price
        )
        db.session.add(cart_item)

    db.session.commit()

    return jsonify({
        "success": True,
        "message": f"Added {product.name} to your cart.",
        "cart_count": cart.total_items,
        "subtotal": cart.subtotal
    })

@app.route("/api/cart/update", methods=["POST"])
def api_cart_update():
    """Updates quantity or removes item from cart."""
    data = request.get_json() or {}
    item_id = data.get("item_id")
    quantity = int(data.get("quantity", 0))

    cart = get_or_create_cart()
    cart_item = CartItem.query.filter_by(id=item_id, cart_id=cart.id).first()

    if not cart_item:
        return jsonify({"success": False, "message": "Item not found in cart."}), 404

    if quantity <= 0:
        db.session.delete(cart_item)
        db.session.commit()
        return jsonify({
            "success": True,
            "message": "Item removed from cart.",
            "cart_count": cart.total_items,
            "subtotal": cart.subtotal
        })

    # Validate against live stock
    inv = PharmacyInventory.query.filter_by(
        pharmacy_id=cart_item.pharmacy_id, product_id=cart_item.product_id
    ).first()
    if inv and quantity > inv.available_stock:
        return jsonify({
            "success": False,
            "message": f"Only {inv.available_stock} units available at {cart_item.pharmacy.name}."
        }), 409

    cart_item.quantity = quantity
    db.session.commit()

    return jsonify({
        "success": True,
        "cart_count": cart.total_items,
        "subtotal": cart.subtotal
    })

@app.route("/api/cart/clear", methods=["POST"])
def api_cart_clear():
    """Empties all items in the cart."""
    cart = get_or_create_cart()
    CartItem.query.filter_by(cart_id=cart.id).delete()
    db.session.commit()
    return jsonify({"success": True, "message": "Cart cleared.", "cart_count": 0, "subtotal": 0})

# -----------------------------------------------------------------------------
# CHECKOUT & TRANSACTIONAL ORDER CREATION
# -----------------------------------------------------------------------------
@app.route("/checkout")
@login_required
def checkout_view():
    """Checkout page: Delivery address, prescription attachment, and payment method."""
    cart = get_or_create_cart()
    if not cart.items:
        flash("Your cart is empty. Please add items to proceed.", "info")
        return redirect(url_for("medicines"))

    user_id = session["user_id"]
    addresses = Address.query.filter_by(user_id=user_id).all()
    user_prescriptions = Prescription.query.filter_by(user_id=user_id).order_by(Prescription.uploaded_at.desc()).all()

    # Calculate authoritative fee breakdown
    subtotal = cart.subtotal
    delivery_fee = 0.0 if subtotal >= 499.0 else 30.0
    tax_amount = round(subtotal * 0.05, 2)
    total_amount = round(subtotal + delivery_fee + tax_amount, 2)

    # Group items by fulfilling pharmacy
    pharmacy_groups = {}
    for item in cart.items:
        p_id = item.pharmacy_id
        if p_id not in pharmacy_groups:
            pharmacy_groups[p_id] = {
                "pharmacy": item.pharmacy,
                "items": []
            }
        pharmacy_groups[p_id]["items"].append(item)

    rzp_key_id, rzp_key_secret, _ = get_razorpay_credentials()
    razorpay_configured = bool(rzp_key_id and rzp_key_secret and not rzp_key_id.startswith("rzp_live_"))

    return render_template(
        "checkout.html",
        active_page="checkout",
        cart=cart,
        addresses=addresses,
        prescriptions=user_prescriptions,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        tax_amount=tax_amount,
        total_amount=total_amount,
        pharmacy_groups=pharmacy_groups,
        razorpay_configured=razorpay_configured
    )

@app.route("/api/checkout", methods=["POST"])
@login_required
def api_checkout():
    """
    Submits checkout transactionally:
    1. Validates cart items and stock in PharmacyInventory.
    2. Atomically increments reserved_quantity.
    3. Enforces prescription validation if any item is Rx-required.
    4. Creates Order, FulfilmentGroup(s), OrderItem(s), DeliveryAssignment, Payment, OrderEvents.
    5. Dispatches customer notification.
    """
    cart = get_or_create_cart()
    if not cart.items:
        return jsonify({"success": False, "message": "Your cart is empty."}), 400

    data = request.get_json() or {}
    user_id = session["user_id"]
    user = db.session.get(User, user_id)

    recipient_name = (data.get("recipient_name") or user.name).strip()
    recipient_phone = (data.get("recipient_phone") or user.phone).strip()
    delivery_address_text = (data.get("delivery_address") or "").strip()
    delivery_locality = (data.get("locality") or "Sevoke Road").strip()
    payment_method = data.get("payment_method", "CASH_ON_DELIVERY")
    prescription_id = data.get("prescription_id")

    if payment_method == "RAZORPAY":
        return jsonify({
            "success": False,
            "message": "Online Razorpay payments must be initiated via /api/payment/create-order and verified server-side."
        }), 400

    if not delivery_address_text:
        return jsonify({"success": False, "message": "Delivery address is required."}), 400

    # 1. Prescription Compliance Check
    requires_rx = cart.requires_prescription
    prescription_record = None
    if requires_rx:
        if not prescription_id:
            return jsonify({
                "success": False,
                "message": "Prescription is required for scheduled medicines in your cart. Please select or upload a valid prescription."
            }), 400
        prescription_record = db.session.get(Prescription, prescription_id)
        if not prescription_record or prescription_record.user_id != user_id:
            return jsonify({"success": False, "message": "Invalid prescription selected."}), 400

    # 2. Transactional Stock Validation & Reservation
    try:
        # Group items by pharmacy
        items_by_pharmacy = {}
        for item in cart.items:
            inv = PharmacyInventory.query.filter_by(
                pharmacy_id=item.pharmacy_id, product_id=item.product_id
            ).with_for_update().first()

            if not inv or inv.available_stock < item.quantity:
                db.session.rollback()
                return jsonify({
                    "success": False,
                    "message": f"Item '{item.product.name}' is out of stock at {item.pharmacy.name}. Please adjust your cart."
                }), 409

            # Reserve inventory
            inv.reserved_quantity += item.quantity
            items_by_pharmacy.setdefault(item.pharmacy_id, []).append((item, inv))

        # 3. Calculate Authoritative Order Totals
        subtotal = cart.subtotal
        delivery_fee = 0.0 if subtotal >= 499.0 else 30.0
        tax_amount = round(subtotal * 0.05, 2)
        total_amount = round(subtotal + delivery_fee + tax_amount, 2)

        # 4. Generate Order Number
        rand_code = random.randint(1000, 9999)
        order_number = f"MN-ORD-2026-{rand_code}"

        initial_status = "PENDING_VERIFICATION" if (requires_rx and prescription_record.status != "APPROVED") else "PLACED"

        new_order = Order(
            order_number=order_number,
            user_id=user_id,
            customer_name=recipient_name,
            customer_phone=recipient_phone,
            customer_email=user.email,
            delivery_address_text=delivery_address_text,
            delivery_locality=delivery_locality,
            delivery_city="Siliguri",
            delivery_pincode=data.get("pincode", "734001"),
            requires_prescription=requires_rx,
            prescription_id=prescription_record.id if prescription_record else None,
            prescription_verified=(prescription_record.status == "APPROVED") if prescription_record else True,
            status=initial_status,
            subtotal=subtotal,
            delivery_fee=delivery_fee,
            tax_amount=tax_amount,
            total_amount=total_amount,
            payment_status="SUCCESSFUL" if payment_method in ["SIMULATED_UPI", "SIMULATED_CARD"] else "PENDING",
            payment_method=payment_method,
            estimated_delivery_time="Within 35-45 minutes",
            created_at=get_utc_now()
        )
        db.session.add(new_order)
        db.session.flush()

        # 5. Create Fulfilment Groups & Order Items
        first_pharmacy = None
        for p_id, item_list in items_by_pharmacy.items():
            pharmacy = db.session.get(Pharmacy, p_id)
            if not first_pharmacy:
                first_pharmacy = pharmacy

            fg = FulfilmentGroup(
                order_id=new_order.id,
                pharmacy_id=p_id,
                status="PENDING",
                accepted_at=None
            )
            db.session.add(fg)
            db.session.flush()

            for cart_item, _ in item_list:
                oi = OrderItem(
                    order_id=new_order.id,
                    fulfilment_group_id=fg.id,
                    product_id=cart_item.product_id,
                    pharmacy_id=p_id,
                    product_name=cart_item.product.name,
                    generic_name=cart_item.product.generic_name,
                    quantity=cart_item.quantity,
                    unit_price=cart_item.unit_price,
                    total_price=cart_item.total_price,
                    is_prescription_required=cart_item.product.is_prescription_required
                )
                db.session.add(oi)

        # 6. Create Delivery Assignment
        pickup_addr = first_pharmacy.address if first_pharmacy else "Sevoke Road, Siliguri"
        rider = User.query.filter_by(role="delivery_operator").first()
        da = DeliveryAssignment(
            order_id=new_order.id,
            operator_id=rider.id if rider else None,
            rider_name=rider.name if rider else "Siliguri Express Partner",
            rider_phone=rider.phone if rider else "+91 98320 54321",
            status="ASSIGNED",
            pickup_address=pickup_addr,
            delivery_address=delivery_address_text,
            delivery_instructions=data.get("instructions", "Call recipient upon arrival"),
            current_lat=first_pharmacy.latitude if first_pharmacy else 26.7360,
            current_lng=first_pharmacy.longitude if first_pharmacy else 88.4325,
            assigned_at=get_utc_now()
        )
        db.session.add(da)

        # 7. Create Payment Record (Simulated Gateway Idempotency)
        txn_ref = f"TXN-SIM-{order_number[-8:]}"
        payment = Payment(
            order_id=new_order.id,
            transaction_ref=txn_ref,
            gateway=payment_method,
            amount=total_amount,
            currency="INR",
            status=new_order.payment_status,
            idempotency_key=f"IDEMP-{new_order.order_number}"
        )
        db.session.add(payment)

        # 8. Create Order Lifecycle Event
        ev = OrderEvent(
            order_id=new_order.id,
            from_status=None,
            to_status=new_order.status,
            triggered_by_id=user_id,
            event_type="ORDER_CREATED",
            message=f"Order {order_number} submitted via {payment_method}. Inventory reserved.",
            created_at=get_utc_now()
        )
        db.session.add(ev)

        # 9. Create In-App Notification
        notif = Notification(
            user_id=user_id,
            title="Order Placed Successfully",
            message=f"Your order {order_number} has been received and routed to nearby Siliguri pharmacy partners.",
            category="order",
            link_url=f"/order/{new_order.order_number}"
        )
        db.session.add(notif)

        # 10. Clear Customer Cart
        CartItem.query.filter_by(cart_id=cart.id).delete()

        db.session.commit()

        try:
            dispatch_notification_event(
                event_type="ORDER_PLACED",
                user_id=user_id,
                event_key=f"ORDER_PLACED:{new_order.order_number}",
                variables={
                    "order_number": new_order.order_number,
                    "amount": f"{new_order.total_amount:.2f}",
                },
                entity_type="Order",
                entity_id=new_order.order_number,
                link_url=f"/order/{new_order.order_number}",
                recipient_phone=new_order.customer_phone,
                create_in_app=False,
            )
        except Exception as notif_err:
            app.logger.warning("Order notification error: %s", notif_err)

        return jsonify({
            "success": True,
            "order_number": new_order.order_number,
            "order_id": new_order.id,
            "redirect_url": url_for("order_tracking", order_number=new_order.order_number),
            "message": f"Order {order_number} placed successfully!"
        }), 201

    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": f"Checkout processing error: {str(e)}"}), 500

# -----------------------------------------------------------------------------
# ORDER TRACKING & CUSTOMER ORDER HISTORY
# -----------------------------------------------------------------------------
@app.route("/order/<order_number>")
@login_required
def order_tracking(order_number):
    """Real-time order tracking with state machine progress stepper, pharmacy details, and receipt."""
    order = Order.query.filter_by(order_number=order_number).first()
    if not order:
        abort(404)

    # Strict permission check: customer owner or authorized staff/admin
    uid = session.get("user_id")
    role = session.get("user_role")
    if order.user_id != uid and role not in ["admin", "pharmacy_staff", "delivery_operator"]:
        abort(403)

    return render_template(
        "order_tracking.html",
        active_page="orders",
        order=order
    )

@app.route("/orders")
@login_required
def orders_list():
    """Customer order history page."""
    user_id = session["user_id"]
    orders = Order.query.filter_by(user_id=user_id).order_by(Order.created_at.desc()).all()
    return render_template(
        "orders.html",
        active_page="orders",
        orders=orders
    )

@app.route("/api/order/<order_number>")
@login_required
def api_get_order(order_number):
    """JSON API endpoint returning live order status and event timeline with strict ownership RBAC."""
    order = Order.query.filter_by(order_number=order_number).first()
    if not order:
        return jsonify({"success": False, "message": "Order not found."}), 404

    uid = session.get("user_id")
    role = session.get("user_role")
    if order.user_id != uid and role not in ["admin", "pharmacy_staff", "delivery_operator"]:
        return jsonify({"success": False, "message": "Unauthorized to view this order."}), 403

    return jsonify({
        "success": True,
        "order": order.to_dict(),
        "status": order.status,
        "items": [i.to_dict() for i in order.items],
        "events": [e.to_dict() for e in order.events],
        "delivery": order.delivery_assignment.to_dict() if order.delivery_assignment else None
    })

@app.route("/api/order/<order_number>/cancel", methods=["POST"])
@login_required
def api_cancel_order(order_number):
    """Cancels order and releases reserved stock back to active inventory."""
    order = Order.query.filter_by(order_number=order_number).first()
    if not order:
        return jsonify({"success": False, "message": "Order not found."}), 404

    user_id = session["user_id"]
    if order.user_id != user_id and session.get("user_role") != "admin":
        return jsonify({"success": False, "message": "Unauthorized to cancel this order."}), 403

    if not order.can_cancel:
        return jsonify({
            "success": False,
            "message": f"Order cannot be cancelled in state '{order.status}'. Medicine is already being prepared or dispatched."
        }), 400

    data = request.get_json() or {}
    reason = data.get("reason", "Cancelled by customer")

    try:
        # Release reserved inventory
        for item in order.items:
            inv = PharmacyInventory.query.filter_by(
                pharmacy_id=item.pharmacy_id, product_id=item.product_id
            ).first()
            if inv:
                inv.reserved_quantity = max(0, inv.reserved_quantity - item.quantity)

        old_status = order.status
        order.status = "CANCELLED"
        order.cancellation_reason = reason
        if order.payment_status == "SUCCESSFUL":
            order.payment_status = "REFUND_PENDING"

        # Record event
        ev = OrderEvent(
            order_id=order.id,
            from_status=old_status,
            to_status="CANCELLED",
            triggered_by_id=user_id,
            event_type="ORDER_CANCELLED",
            message=f"Order cancelled by customer. Reason: {reason}. Inventory reservations released.",
            created_at=get_utc_now()
        )
        db.session.add(ev)

        # Notify customer
        notif = Notification(
            user_id=order.user_id,
            title="Order Cancelled",
            message=f"Order {order.order_number} has been cancelled and any reserved payments set for refund.",
            category="order",
            link_url=f"/order/{order.order_number}"
        )
        db.session.add(notif)

        db.session.commit()
        try:
            dispatch_notification_event(
                event_type="ORDER_CANCELLED",
                user_id=order.user_id,
                event_key=f"ORDER_CANCELLED:{order.order_number}",
                variables={"order_number": order.order_number},
                entity_type="Order",
                entity_id=order.order_number,
                link_url=f"/order/{order.order_number}",
                recipient_phone=order.customer_phone,
                create_in_app=False,
            )
        except Exception as notif_err:
            app.logger.warning("Order cancel notification error: %s", notif_err)
        return jsonify({"success": True, "message": "Order cancelled successfully.", "status": "CANCELLED"})

    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": str(e)}), 500

# -----------------------------------------------------------------------------
# PHARMACY PARTNER & INVENTORY ENGINE
# -----------------------------------------------------------------------------
@app.route("/pharmacy-dashboard")
@pharmacy_required
def pharmacy_dashboard():
    """Pharmacy partner console: Operating profile, incoming orders, Rx review, and stock levels."""
    user_id = session["user_id"]
    user = db.session.get(User, user_id)

    # If admin, can view selected pharmacy or default to first
    pharmacy_id = request.args.get("pharmacy_id", type=int)
    if not pharmacy_id:
        pharmacy_id = user.pharmacy_id or 1

    pharmacy = db.session.get(Pharmacy, pharmacy_id)
    if not pharmacy:
        abort(404)

    # Incoming paid / COD orders for this pharmacy (exclude unpaid Razorpay pending/failed attempts)
    fulfilment_groups = FulfilmentGroup.query.join(Order).filter(
        FulfilmentGroup.pharmacy_id == pharmacy.id,
        ~Order.status.in_(["PAYMENT_PENDING", "PAYMENT_FAILED"])
    ).order_by(FulfilmentGroup.id.desc()).all()

    # Low stock items (< 10 units)
    inventory_items = PharmacyInventory.query.filter_by(
        pharmacy_id=pharmacy.id
    ).all()
    low_stock_items = [item for item in inventory_items if item.is_low_stock]

    # Prescription review queue
    pending_prescriptions = Prescription.query.filter_by(
        status="PENDING_VERIFICATION"
    ).order_by(Prescription.uploaded_at.desc()).all()

    all_pharmacies = Pharmacy.query.all() if user.is_admin else [pharmacy]

    return render_template(
        "pharmacy_dashboard.html",
        active_page="pharmacy_dashboard",
        pharmacy=pharmacy,
        all_pharmacies=all_pharmacies,
        fulfilment_groups=fulfilment_groups,
        inventory_items=inventory_items,
        low_stock_items=low_stock_items,
        pending_prescriptions=pending_prescriptions
    )

@app.route("/api/pharmacy/order/<int:order_id>/action", methods=["POST"])
@pharmacy_required
def api_pharmacy_order_action(order_id):
    """Pharmacy actions: Accept, Reject, Mark Preparing, Mark Ready for Pickup."""
    data = request.get_json() or {}
    action = data.get("action") # accept, reject, preparing, ready_pickup
    notes = data.get("notes", "")

    order = db.session.get(Order, order_id)
    if not order:
        return jsonify({"success": False, "message": "Order not found."}), 404

    user = db.session.get(User, session["user_id"])
    pharmacy_id = user.pharmacy_id or 1

    fg = FulfilmentGroup.query.filter_by(order_id=order.id, pharmacy_id=pharmacy_id).first()
    if not fg and not user.is_admin:
        return jsonify({"success": False, "message": "Unauthorized for this order's fulfilment."}), 403

    old_status = order.status
    if action == "accept":
        if fg:
            fg.status = "ACCEPTED"
            fg.accepted_at = get_utc_now()
        order.status = "ACCEPTED"
        msg = f"Pharmacy accepted order and started inventory packing."
    elif action == "reject":
        if order.status not in ("REJECTED", "CANCELLED"):
            if fg:
                fg.status = "REJECTED"
            order.status = "REJECTED"
            order.cancellation_reason = f"Rejected by pharmacy: {notes}"
            # Release inventory only once
            for item in order.items:
                if item.pharmacy_id == pharmacy_id:
                    inv = PharmacyInventory.query.filter_by(
                        pharmacy_id=pharmacy_id, product_id=item.product_id
                    ).with_for_update().first()
                    if inv:
                        inv.reserved_quantity = max(0, inv.reserved_quantity - item.quantity)
        msg = f"Order rejected by pharmacy: {notes}"
    elif action == "preparing":
        if fg:
            fg.status = "PREPARING"
        order.status = "PREPARING"
        msg = "Pharmacy is preparing and verifying medicines."
    elif action == "ready_pickup":
        if fg:
            fg.status = "READY_FOR_PICKUP"
            fg.ready_at = get_utc_now()
        order.status = "READY_FOR_PICKUP"
        msg = "Order packed and waiting for delivery rider pickup."
    else:
        return jsonify({"success": False, "message": "Invalid action."}), 400

    # Log event
    ev = OrderEvent(
        order_id=order.id,
        from_status=old_status,
        to_status=order.status,
        triggered_by_id=user.id,
        event_type=f"PHARMACY_{action.upper()}",
        message=msg,
        created_at=get_utc_now()
    )
    db.session.add(ev)

    # Notify customer
    notif = Notification(
        user_id=order.user_id,
        title=f"Order Update: {order.status}",
        message=msg,
        category="order",
        link_url=f"/order/{order.order_number}"
    )
    db.session.add(notif)

    db.session.commit()

    try:
        action_event_map = {
            "accept": "ORDER_ACCEPTED",
            "preparing": "ORDER_PREPARING",
            "ready_pickup": "ORDER_DISPATCHED",
            "reject": "ORDER_CANCELLED",
        }
        ev_type = action_event_map.get(action)
        if ev_type and order.user_id:
            dispatch_notification_event(
                event_type=ev_type,
                user_id=order.user_id,
                event_key=f"{ev_type}:{order.order_number}:{action}",
                variables={"order_number": order.order_number},
                entity_type="Order",
                entity_id=order.order_number,
                link_url=f"/order/{order.order_number}",
                recipient_phone=order.customer_phone,
                create_in_app=False,
            )
    except Exception as notif_err:
        app.logger.warning("Pharmacy action notification error: %s", notif_err)

    return jsonify({"success": True, "order_status": order.status, "message": msg})

@app.route("/api/pharmacy/inventory/update", methods=["POST"])
@pharmacy_required
def api_pharmacy_inventory_update():
    """Adjusts stock quantities, unit price, or availability for a product in a pharmacy."""
    data = request.get_json() or {}
    inventory_id = data.get("inventory_id")
    new_stock = data.get("stock_quantity")
    new_price = data.get("unit_price")

    inv = db.session.get(PharmacyInventory, inventory_id)
    if not inv:
        return jsonify({"success": False, "message": "Inventory record not found."}), 404

    try:
        if new_stock is not None:
            inv.stock_quantity = max(0, int(new_stock))
            inv.is_available = (inv.stock_quantity > 0)
            inv.last_restocked_at = get_utc_now()
        if new_price is not None:
            inv.unit_price = max(1.0, float(new_price))

        db.session.commit()
        return jsonify({
            "success": True,
            "message": f"Stock updated for {inv.product.name}.",
            "inventory": inv.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": str(e)}), 500

# -----------------------------------------------------------------------------
# SECURE PRESCRIPTION UPLOAD & VERIFICATION WORKFLOW
# -----------------------------------------------------------------------------
@app.route("/prescriptions")
@login_required
def prescriptions_view():
    """Customer prescription management portal."""
    user_id = session["user_id"]
    user_prescriptions = Prescription.query.filter_by(
        user_id=user_id
    ).order_by(Prescription.uploaded_at.desc()).all()

    return render_template(
        "prescriptions.html",
        active_page="prescriptions",
        prescriptions=user_prescriptions
    )

@app.route("/api/prescriptions/upload", methods=["POST"])
@login_required
def api_upload_prescription():
    """
    Securely uploads prescription file to private instance storage outside static directory.
    Validates mime type, size, generates safe randomized code, and extracts text helper keywords.
    """
    if "prescription_file" not in request.files:
        return jsonify({"success": False, "message": "No prescription file provided."}), 400

    file = request.files["prescription_file"]
    ok_file, err_msg, file_ext, file_bytes = validate_uploaded_file(
        file, allowed_exts=app.config["ALLOWED_EXTENSIONS"], max_bytes=app.config["MAX_CONTENT_LENGTH"]
    )
    if not ok_file:
        return jsonify({"success": False, "message": err_msg}), 400

    user_id = session["user_id"]
    user = db.session.get(User, user_id)
    patient_name = request.form.get("patient_name", user.name).strip()
    doctor_name = request.form.get("doctor_name", "Consultant Doctor").strip()

    # Generate unique code and safe randomized filename
    rx_code = f"RX-2026-{random.randint(1000, 9999)}"
    safe_filename = f"{rx_code}_{uuid.uuid4().hex[:8]}.{file_ext}"
    dest_path = resolve_safe_instance_path(app.config["UPLOAD_FOLDER"], safe_filename)
    if not dest_path:
        return jsonify({"success": False, "message": "Invalid storage destination."}), 400

    with open(dest_path, "wb") as fh:
        fh.write(file_bytes)
    file_size = len(file_bytes)

    # Basic OCR helper simulation: extracts date and standard Siliguri clinic keywords
    extracted_text = f"Sample Rx OCR Helper: Verified patient {patient_name}; Consultation date {date.today().isoformat()}; Siliguri Medical Clinic."

    prescription = Prescription(
        prescription_code=rx_code,
        user_id=user_id,
        patient_name=patient_name,
        doctor_name=doctor_name,
        file_path=safe_filename,
        original_filename=secure_filename(file.filename),
        file_type=file.content_type or f"image/{file_ext}",
        file_size=file_size,
        status="PENDING_VERIFICATION",
        extracted_text=extracted_text,
        uploaded_at=get_utc_now()
    )
    db.session.add(prescription)
    db.session.commit()

    try:
            dispatch_notification_event(
                event_type="PRESCRIPTION_UPLOADED",
                user_id=session["user_id"],
                event_key=f"PRESCRIPTION_UPLOADED:{prescription.prescription_code}",
                variables={"ref": prescription.prescription_code},
                entity_type="Prescription",
                entity_id=str(prescription.id),
                link_url="/prescriptions",
                create_in_app=True,
            )
    except Exception as notif_err:
        app.logger.warning("Prescription upload notification error: %s", notif_err)

    return jsonify({
        "success": True,
        "message": "Prescription uploaded successfully and queued for pharmacist verification.",
        "prescription": prescription.to_dict()
    }), 201

@app.route("/prescription/view/<int:prescription_id>")
@login_required
def view_prescription_file(prescription_id):
    """
    Authorized private file viewer:
    Restricted to prescription owner, pharmacy staff, or admin.
    Returns 403 Forbidden to any unauthorized user.
    """
    prescription = db.session.get(Prescription, prescription_id)
    if not prescription:
        abort(404)

    uid = session.get("user_id")
    role = session.get("user_role")
    if not can_access_prescription(prescription, uid, role):
        abort(403)

    filepath = resolve_safe_instance_path(app.config["UPLOAD_FOLDER"], prescription.file_path)
    if not filepath or not os.path.exists(filepath):
        abort(404)

    return send_file(filepath, download_name=secure_filename(prescription.original_filename or "prescription"), as_attachment=True)

@app.route("/api/prescription/<int:prescription_id>/review", methods=["POST"])
@pharmacy_required
def api_review_prescription(prescription_id):
    """Pharmacy staff or admin reviews prescription (Approve, Reject, Request Info)."""
    data = request.get_json() or {}
    status = data.get("status") # APPROVED, REJECTED, INFO_REQUIRED
    notes = data.get("notes", "").strip()

    if status not in ["APPROVED", "REJECTED", "INFO_REQUIRED"]:
        return jsonify({"success": False, "message": "Invalid review status."}), 400

    prescription = db.session.get(Prescription, prescription_id)
    if not prescription:
        return jsonify({"success": False, "message": "Prescription not found."}), 404

    reviewer_id = session["user_id"]
    prescription.status = status
    prescription.reviewer_id = reviewer_id
    prescription.reviewer_notes = notes
    prescription.reviewed_at = get_utc_now()

    # If linked to an order waiting for verification, update order status
    linked_orders = Order.query.filter_by(prescription_id=prescription.id).all()
    for o in linked_orders:
        if status == "APPROVED":
            o.prescription_verified = True
            if o.status == "PENDING_VERIFICATION":
                o.status = "PLACED"
        elif status in ["REJECTED", "INFO_REQUIRED"]:
            o.prescription_verified = False

    # Notify customer
    notif = Notification(
        user_id=prescription.user_id,
        title=f"Prescription Review: {status}",
        message=f"Pharmacist review for {prescription.prescription_code}: {status}. {notes}",
        category="prescription",
        link_url="/prescriptions"
    )
    db.session.add(notif)

    db.session.commit()

    try:
        if prescription.user_id:
            dispatch_notification_event(
                event_type="PRESCRIPTION_REVIEWED",
                user_id=prescription.user_id,
                event_key=f"PRESCRIPTION_REVIEWED:{prescription.prescription_code}:{status}",
                variables={
                    "ref": prescription.prescription_code,
                    "status": status,
                },
                entity_type="Prescription",
                entity_id=str(prescription.id),
                link_url="/prescriptions",
                create_in_app=False,
            )
    except Exception as notif_err:
        app.logger.warning("Prescription review notification error: %s", notif_err)

    return jsonify({"success": True, "message": f"Prescription marked as {status}."})

# -----------------------------------------------------------------------------
# DELIVERY MANAGEMENT DASHBOARD
# -----------------------------------------------------------------------------
@app.route("/delivery-dashboard")
@delivery_required
def delivery_dashboard():
    """Delivery operator console for assigned order fulfillment in Siliguri."""
    user_id = session["user_id"]
    user = db.session.get(User, user_id)

    if user.is_admin:
        assignments = DeliveryAssignment.query.order_by(DeliveryAssignment.id.desc()).all()
    else:
        assignments = DeliveryAssignment.query.filter_by(
            operator_id=user_id
        ).order_by(DeliveryAssignment.id.desc()).all()

    return render_template(
        "delivery_dashboard.html",
        active_page="delivery_dashboard",
        assignments=assignments
    )

@app.route("/api/delivery/<int:assignment_id>/update-status", methods=["POST"])
@delivery_required
def api_delivery_update_status(assignment_id):
    """Updates delivery rider status (Picked Up, Out for Delivery, Delivered with POD)."""
    data = request.get_json() or {}
    status = data.get("status") # ARRIVED_AT_PHARMACY, PICKED_UP, OUT_FOR_DELIVERY, DELIVERED
    pod = data.get("proof_of_delivery", "")

    da = db.session.get(DeliveryAssignment, assignment_id)
    if not da:
        return jsonify({"success": False, "message": "Assignment not found."}), 404

    order = da.order
    old_status = da.status
    da.status = status

    if status == "PICKED_UP":
        da.picked_up_at = get_utc_now()
        order.status = "DISPATCHED"
        msg = f"Delivery partner {da.rider_name} picked up the package from pharmacy."
    elif status == "OUT_FOR_DELIVERY":
        order.status = "DISPATCHED"
        msg = f"Delivery partner is en route to {order.delivery_locality}."
    elif status == "DELIVERED":
        was_delivered = (order.status == "DELIVERED")
        da.delivered_at = da.delivered_at or get_utc_now()
        da.proof_of_delivery = pod or f"Delivered to {order.customer_name} (Siliguri Region)"
        order.status = "DELIVERED"
        order.payment_status = "SUCCESSFUL"

        # Deduct actual inventory permanently only once (idempotent)
        if not was_delivered:
            for item in order.items:
                inv = PharmacyInventory.query.filter_by(
                    pharmacy_id=item.pharmacy_id, product_id=item.product_id
                ).with_for_update().first()
                if inv:
                    inv.stock_quantity = max(0, inv.stock_quantity - item.quantity)
                    inv.reserved_quantity = max(0, inv.reserved_quantity - item.quantity)

        msg = f"Package delivered successfully! Proof: {da.proof_of_delivery}"
    else:
        msg = f"Delivery status updated to {status}."

    # Record event
    ev = OrderEvent(
        order_id=order.id,
        from_status=order.status,
        to_status=order.status,
        triggered_by_id=session["user_id"],
        event_type=f"DELIVERY_{status}",
        message=msg,
        created_at=get_utc_now()
    )
    db.session.add(ev)

    # Notify customer
    notif = Notification(
        user_id=order.user_id,
        title=f"Delivery Status: {status}",
        message=msg,
        category="order",
        link_url=f"/order/{order.order_number}"
    )
    db.session.add(notif)

    db.session.commit()

    try:
        delivery_ev_map = {
            "PICKED_UP": "DELIVERY_PARTNER_ASSIGNED",
            "OUT_FOR_DELIVERY": "ORDER_OUT_FOR_DELIVERY",
            "DELIVERED": "ORDER_DELIVERED",
        }
        ev_type = delivery_ev_map.get(status)
        if ev_type and order.user_id:
            rider_name = da.rider_name or (da.operator.name if da.operator else "MediNear Partner")
            dispatch_notification_event(
                event_type=ev_type,
                user_id=order.user_id,
                event_key=f"{ev_type}:{order.order_number}",
                variables={
                    "order_number": order.order_number,
                    "rider_name": rider_name,
                    "locality": order.delivery_locality or "Siliguri",
                },
                entity_type="Order",
                entity_id=order.order_number,
                link_url=f"/order/{order.order_number}",
                recipient_phone=order.customer_phone,
                create_in_app=False,
            )
            if status == "PICKED_UP":
                dispatch_notification_event(
                    event_type="ORDER_DISPATCHED",
                    user_id=order.user_id,
                    event_key=f"ORDER_DISPATCHED:{order.order_number}",
                    variables={"order_number": order.order_number},
                    entity_type="Order",
                    entity_id=order.order_number,
                    link_url=f"/order/{order.order_number}",
                    recipient_phone=order.customer_phone,
                    create_in_app=False,
                )
    except Exception as notif_err:
        app.logger.warning("Delivery notification error: %s", notif_err)

    return jsonify({"success": True, "status": da.status, "message": msg})

# -----------------------------------------------------------------------------
# DIAGNOSTIC LABORATORIES & LAB TEST BOOKINGS
# -----------------------------------------------------------------------------
@app.route("/lab-tests")
def lab_tests():
    """Diagnostic test catalogue and accredited laboratory listings."""
    category = request.args.get("category", "")
    lab_id = request.args.get("lab_id", type=int)
    search = request.args.get("query", "").strip()

    test_query = LabTest.query.filter_by(is_active=True)
    if category:
        test_query = test_query.filter(LabTest.category.ilike(f"%{category}%"))
    if lab_id:
        test_query = test_query.filter_by(lab_id=lab_id)
    if search:
        test_query = test_query.filter(
            (LabTest.test_name.ilike(f"%{search}%")) |
            (LabTest.description.ilike(f"%{search}%"))
        )

    tests = test_query.all()
    laboratories = Laboratory.query.all()

    categories = [
        "Routine Blood Tests",
        "Diabetic Profiles",
        "Thyroid Care",
        "Lipid & Cardiac",
        "Liver & Kidney",
        "Full Body Checkup"
    ]

    return render_template(
        "lab_tests.html",
        active_page="lab_tests",
        tests=tests,
        laboratories=laboratories,
        categories=categories,
        selected_category=category,
        selected_lab_id=lab_id,
        search_query=search
    )

@app.route("/lab-test/<int:test_id>")
def lab_test_details(test_id):
    """Detailed information for a diagnostic lab test."""
    test = db.session.get(LabTest, test_id)
    if not test:
        abort(404)

    related = LabTest.query.filter(
        LabTest.category == test.category, LabTest.id != test.id
    ).limit(3).all()

    return render_template(
        "lab_test_details.html",
        active_page="lab_tests",
        test=test,
        related_tests=related
    )

@app.route("/api/lab-tests")
def api_lab_tests():
    """JSON API returning diagnostic test catalogue."""
    category = request.args.get("category")
    tests_query = LabTest.query.filter_by(is_active=True)
    if category:
        tests_query = tests_query.filter(LabTest.category.ilike(f"%{category}%"))
    return jsonify({
        "success": True,
        "tests": [t.to_dict() for t in tests_query.all()]
    })

@app.route("/api/lab-tests/book", methods=["POST"])
@login_required
def api_book_lab_test():
    """Books diagnostic lab test with home sample collection or lab walk-in option."""
    data = request.get_json() or {}
    test_id = data.get("test_id")
    lab_id = data.get("lab_id")
    patient_name = data.get("patient_name", "").strip()
    patient_phone = data.get("patient_phone", "").strip()
    booking_date = data.get("booking_date")
    time_slot = data.get("time_slot", "08:00 AM")
    collection_type = data.get("collection_type", "Home Collection")
    collection_address = data.get("collection_address", "Sevoke Road, Siliguri")

    test = db.session.get(LabTest, test_id)
    if not test:
        return jsonify({"success": False, "message": "Diagnostic test not found."}), 404

    booking_ref = f"MN-LAB-{random.randint(1000, 9999)}"
    user_id = session["user_id"]

    booking = LabBooking(
        booking_ref=booking_ref,
        user_id=user_id,
        lab_id=lab_id or test.lab_id,
        test_id=test.id,
        patient_name=patient_name or "Patient",
        patient_phone=patient_phone or "9876543210",
        patient_age=int(data.get("patient_age", 30)),
        patient_gender=data.get("patient_gender", "Other"),
        collection_type=collection_type,
        collection_address=collection_address,
        collection_locality=data.get("locality", "Sevoke Road"),
        booking_date=booking_date or date.today().isoformat(),
        time_slot=time_slot,
        fee=test.price,
        status="Confirmed",
        created_at=get_utc_now()
    )
    db.session.add(booking)

    # Customer notification
    notif = Notification(
        user_id=user_id,
        title="Lab Test Confirmed",
        message=f"Your booking for {test.test_name} ({booking_ref}) on {booking.booking_date} has been confirmed.",
        category="lab",
        link_url="/dashboard"
    )
    db.session.add(notif)

    db.session.commit()

    try:
        dispatch_notification_event(
            event_type="LAB_TEST_BOOKED",
            user_id=user_id,
            event_key=f"LAB_TEST_BOOKED:{booking.booking_ref}",
            variables={
                "test_name": test.test_name,
                "ref": booking.booking_ref,
                "date": booking.booking_date,
                "time_slot": booking.time_slot,
            },
            entity_type="LabBooking",
            entity_id=booking.booking_ref,
            link_url="/dashboard",
            recipient_phone=booking.patient_phone,
            create_in_app=False,
        )
    except Exception as notif_err:
        app.logger.warning("Lab booking notification error: %s", notif_err)

    return jsonify({
        "success": True,
        "booking_ref": booking.booking_ref,
        "message": f"Diagnostic test {test.test_name} booked successfully (Ref: {booking_ref})."
    }), 201


@app.route("/api/admin/lab-bookings/<int:booking_id>/complete", methods=["POST"])
@admin_required
def api_admin_complete_lab_booking(booking_id):
    """Marks a diagnostic lab test booking as Completed and notifies the patient without exposing PHI."""
    booking = db.session.get(LabBooking, booking_id)
    if not booking:
        return jsonify({"success": False, "message": "Lab booking not found."}), 404

    booking.status = "Completed"
    db.session.commit()

    try:
        if booking.user_id:
            dispatch_notification_event(
                event_type="LAB_TEST_COMPLETED",
                user_id=booking.user_id,
                event_key=f"LAB_TEST_COMPLETED:{booking.booking_ref}",
                variables={"ref": booking.booking_ref},
                entity_type="LabBooking",
                entity_id=booking.booking_ref,
                link_url="/health-hub?tab=reports",
                recipient_phone=booking.patient_phone,
                create_in_app=True,
            )
    except Exception as notif_err:
        app.logger.warning("Lab completion notification error: %s", notif_err)

    return jsonify({"success": True, "booking_ref": booking.booking_ref, "status": booking.status})

# -----------------------------------------------------------------------------
# NOTIFICATIONS & ADDRESS BOOK
# -----------------------------------------------------------------------------
@app.route("/notifications")
@login_required
def notifications_view():
    """In-app notifications center."""
    user_id = session["user_id"]
    notifs = Notification.query.filter_by(
        user_id=user_id
    ).order_by(Notification.created_at.desc()).all()

    # Mark all read
    for n in notifs:
        n.is_read = True
    db.session.commit()

    return render_template(
        "notifications.html",
        active_page="notifications",
        notifications=notifs
    )

@app.route("/api/notifications/unread-count")
def api_unread_notifications_count():
    """Returns unread notification count for badge display."""
    if "user_id" not in session:
        return jsonify({"count": 0})
    count = Notification.query.filter_by(
        user_id=session["user_id"], is_read=False
    ).count()
    return jsonify({"count": count})

@app.route("/api/user/addresses", methods=["GET"])
@login_required
def api_user_addresses():
    """Returns saved Siliguri addresses for current user."""
    addrs = Address.query.filter_by(user_id=session["user_id"]).all()
    return jsonify({"success": True, "addresses": [a.to_dict() for a in addrs]})

@app.route("/api/user/addresses/add", methods=["POST"])
@login_required
def api_user_address_add():
    """Adds a new delivery address in Siliguri."""
    data = request.get_json() or {}
    user_id = session["user_id"]
    addr = Address(
        user_id=user_id,
        label=data.get("label", "Home"),
        recipient_name=data.get("recipient_name", "Arun Kumar"),
        recipient_phone=data.get("recipient_phone", "9876543210"),
        street_address=data.get("street_address", "Sevoke Road"),
        locality=data.get("locality", "Sevoke Road"),
        city="Siliguri",
        pincode=data.get("pincode", "734001"),
        landmark=data.get("landmark", ""),
        is_default=bool(data.get("is_default", False))
    )
    db.session.add(addr)
    db.session.commit()
    return jsonify({"success": True, "address": addr.to_dict()}), 201

@app.route("/api/user/addresses/<int:address_id>/delete", methods=["POST"])
@login_required
def api_user_address_delete(address_id):
    """Deletes a saved delivery address."""
    addr = db.session.get(Address, address_id)
    if not addr or addr.user_id != session["user_id"]:
        return jsonify({"success": False, "message": "Address not found or unauthorized."}), 404
    db.session.delete(addr)
    db.session.commit()
    return jsonify({"success": True, "message": "Address deleted."})

# -----------------------------------------------------------------------------
# CUSTOMER FAVORITES (SAVED PRODUCTS, DOCTORS & TESTS)
# -----------------------------------------------------------------------------
@app.route("/api/favorites/toggle", methods=["POST"])
@login_required
def api_toggle_favorite():
    """Toggles favorite product, doctor, or test for the authenticated user."""
    data = request.get_json() or {}
    item_type = data.get("item_type", "product").strip().lower()
    item_id = data.get("item_id")

    if not item_id:
        return jsonify({"success": False, "message": "Item ID required."}), 400

    try:
        item_id = int(item_id)
    except (ValueError, TypeError):
        return jsonify({"success": False, "message": "Invalid Item ID."}), 400

    user_id = session["user_id"]
    fav = Favorite.query.filter_by(user_id=user_id, item_type=item_type, item_id=item_id).first()
    if fav:
        db.session.delete(fav)
        db.session.commit()
        return jsonify({"success": True, "is_favorite": False, "favorited": False, "message": f"Removed from saved {item_type}s."})
    else:
        new_fav = Favorite(user_id=user_id, item_type=item_type, item_id=item_id, created_at=get_utc_now())
        db.session.add(new_fav)
        db.session.commit()
        return jsonify({"success": True, "is_favorite": True, "favorited": True, "message": f"Saved to your favorites!"})

@app.route("/api/favorites/list")
@login_required
def api_list_favorites():
    """Returns authenticated user's favorite products and doctors."""
    user_id = session["user_id"]
    favs = Favorite.query.filter_by(user_id=user_id).all()
    fav_product_ids = [f.item_id for f in favs if f.item_type == "product"]
    fav_doctor_ids = [f.item_id for f in favs if f.item_type == "doctor"]

    products = Product.query.filter(Product.id.in_(fav_product_ids)).all() if fav_product_ids else []
    doctors = Doctor.query.filter(Doctor.id.in_(fav_doctor_ids)).all() if fav_doctor_ids else []

    return jsonify({
        "success": True,
        "favorite_products": [p.to_dict() for p in products],
        "favorite_doctors": [d.to_dict() for d in doctors],
        "favorites": [f.to_dict() for f in favs]
    })

# -----------------------------------------------------------------------------
# CUSTOMER SUPPORT & GRIEVANCE REDRESSAL SYSTEM
# -----------------------------------------------------------------------------
@app.route("/api/complaints/submit", methods=["POST"])
@login_required
def api_submit_complaint():
    """Patient support grievance ticket submission."""
    data = request.get_json() or {}
    user_id = session["user_id"]
    category = data.get("category", "GENERAL").strip().upper()
    subject = (data.get("subject") or "").strip()
    description = (data.get("description") or "").strip()
    ref_id = (data.get("reference_id") or "").strip()

    if not subject or not description:
        return jsonify({"success": False, "message": "Subject and description are required."}), 400

    rand_tkt = random.randint(1000, 9999)
    ticket_number = f"MN-TKT-2026-{rand_tkt}"

    complaint = Complaint(
        ticket_number=ticket_number,
        user_id=user_id,
        category=category,
        reference_id=ref_id if ref_id else None,
        subject=subject,
        description=description,
        status="OPEN",
        created_at=get_utc_now()
    )
    db.session.add(complaint)

    # In-app confirmation
    notif = Notification(
        user_id=user_id,
        title="Support Ticket Created",
        message=f"Your support ticket {ticket_number} ('{subject}') has been registered. Our Siliguri team will investigate shortly.",
        category="alert",
        link_url="/dashboard"
    )
    db.session.add(notif)

    log_audit_event(
        action="COMPLAINT_FILED",
        target_type="Complaint",
        target_id=ticket_number,
        details=f"Category: {category}, Subject: {subject}",
        user_id=user_id,
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": f"Support ticket {ticket_number} submitted successfully.",
        "ticket_number": ticket_number,
        "complaint": complaint.to_dict()
    }), 201

@app.route("/api/complaints/my-tickets")
@login_required
def api_my_complaints():
    """Lists customer's support tickets."""
    user_id = session["user_id"]
    tickets = Complaint.query.filter_by(user_id=user_id).order_by(Complaint.created_at.desc()).all()
    return jsonify({
        "success": True,
        "tickets": [t.to_dict() for t in tickets],
        "complaints": [t.to_dict() for t in tickets]
    })

@app.route("/api/admin/complaints/<ticket_number>/resolve", methods=["POST"])
@admin_required
def api_admin_resolve_complaint(ticket_number):
    """Admin endpoint to resolve customer grievance ticket."""
    complaint = Complaint.query.filter_by(ticket_number=ticket_number).first()
    if not complaint:
        return jsonify({"success": False, "message": "Ticket not found."}), 404

    data = request.get_json() or {}
    notes = (data.get("resolution_notes") or data.get("notes") or "Resolved by administration.").strip()

    complaint.status = "RESOLVED"
    complaint.resolution_notes = notes
    complaint.resolved_at = get_utc_now()

    # Customer notification
    notif = Notification(
        user_id=complaint.user_id,
        title="Support Ticket Resolved",
        message=f"Ticket {ticket_number} has been resolved: {notes}",
        category="alert",
        link_url="/dashboard"
    )
    db.session.add(notif)

    log_audit_event(
        action="COMPLAINT_RESOLVED",
        target_type="Complaint",
        target_id=ticket_number,
        details=f"Ticket resolved with notes: {notes}",
        user_id=session.get("user_id"),
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": f"Support ticket {ticket_number} marked as resolved.",
        "complaint": complaint.to_dict()
    })

@app.route("/api/admin/complaints")
@admin_required
def api_admin_list_complaints():
    """Admin endpoint to list all customer complaints."""
    tickets = Complaint.query.order_by(Complaint.created_at.desc()).all()
    return jsonify({
        "success": True,
        "complaints": [t.to_dict() for t in tickets],
        "tickets": [t.to_dict() for t in tickets]
    })

# -----------------------------------------------------------------------------
# PAYMENTS ABSTRACTION, SIGNED WEBHOOK & REFUND ENGINE
# -----------------------------------------------------------------------------
@app.route("/api/payments/webhook", methods=["POST"])
@csrf.exempt
@limiter.limit("60 per minute")
def api_payment_webhook():
    """
    Signed Payment Webhook Endpoint:
    - Verifies HMAC signature via PAYMENT_WEBHOOK_SECRET or RAZORPAY_WEBHOOK_SECRET in production/when set.
    - In local/test simulation mode, permits authenticated admin requests only.
    - Idempotent transaction processing via idempotency_key.
    """
    raw_body = request.get_data(as_text=True) or ""
    sig_header = (request.headers.get("X-Webhook-Signature") or request.headers.get("X-Razorpay-Signature") or "").strip()
    webhook_secret = (os.environ.get("PAYMENT_WEBHOOK_SECRET") or os.environ.get("RAZORPAY_WEBHOOK_SECRET") or "").strip()

    if webhook_secret:
        expected_sig = hmac.new(webhook_secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
        if not sig_header or not hmac.compare_digest(sig_header, expected_sig):
            return jsonify({"success": False, "message": "Invalid webhook signature."}), 403
    elif app.config.get("IS_PRODUCTION"):
        return jsonify({"success": False, "message": "Webhook signature secret not configured for production."}), 503
    elif session.get("user_role") != "admin":
        return jsonify({"success": False, "message": "Unsigned webhook requires authenticated admin simulation."}), 403

    payload = request.get_json(silent=True) or {}
    event_type = payload.get("event") or payload.get("event_type")
    if not event_type:
        st = (payload.get("status") or "").lower()
        if st in ["success", "successful", "captured", "paid"]:
            event_type = "payment.captured"
        elif st in ["failed", "cancelled"]:
            event_type = "payment.failed"
        elif st in ["refunded", "refund"]:
            event_type = "refund.processed"
        else:
            event_type = "payment.captured"

    transaction_ref = (
        payload.get("transaction_ref") or
        payload.get("gateway_payment_id") or
        payload.get("payment_id") or
        payload.get("id")
    )
    order_number = payload.get("order_number")
    idempotency_key = payload.get("idempotency_key") or request.headers.get("X-Idempotency-Key") or transaction_ref

    if not transaction_ref:
        return jsonify({"success": False, "message": "Transaction reference is required."}), 400

    # Idempotency Check: Prevent duplicate webhook event processing
    existing_event = PaymentEvent.query.filter_by(signature=idempotency_key).first()
    if existing_event and existing_event.is_processed:
        return jsonify({
            "success": True,
            "message": "Duplicate payment event ignored (idempotent).",
            "idempotent": True
        }), 200

    # Find associated payment or order
    order = None
    if order_number:
        order = Order.query.filter_by(order_number=order_number).first()
    
    payment = Payment.query.filter_by(transaction_ref=transaction_ref).first()
    if not payment and order:
        payment = Payment.query.filter_by(order_id=order.id).first()

    if not payment and order:
        payment = Payment(
            order_id=order.id,
            transaction_ref=transaction_ref,
            gateway=payload.get("gateway", "SIMULATED_GATEWAY"),
            amount=order.total_amount,
            currency="INR",
            status="PENDING",
            idempotency_key=idempotency_key,
            created_at=get_utc_now()
        )
        db.session.add(payment)
        db.session.flush()

    if payment:
        pe = PaymentEvent(
            payment_id=payment.id,
            event_type=event_type,
            payload_json=json.dumps(payload),
            signature=idempotency_key,
            is_processed=True,
            created_at=get_utc_now()
        )
        db.session.add(pe)

        if event_type in ["payment.captured", "payment.success"]:
            payment.status = "SUCCESSFUL"
            if payment.order:
                payment.order.payment_status = "SUCCESSFUL"
        elif event_type in ["payment.failed"]:
            payment.status = "FAILED"
            if payment.order:
                payment.order.payment_status = "FAILED"
        elif event_type in ["refund.processed", "refund.completed"]:
            payment.status = "REFUNDED"
            if payment.order:
                payment.order.payment_status = "REFUNDED"

        log_audit_event(
            action=f"WEBHOOK_{event_type.upper().replace('.', '_')}",
            target_type="Payment",
            target_id=payment.transaction_ref,
            details=f"Event {event_type} processed for payment {payment.id}",
            ip_address=request.remote_addr
        )

        db.session.commit()
        return jsonify({
            "success": True,
            "message": f"Payment webhook event '{event_type}' processed successfully.",
            "payment_id": payment.id,
            "status": payment.status
        }), 200

    return jsonify({"success": False, "message": "No matching order or payment found for webhook."}), 404

@app.route("/api/payments/<int:payment_id>/refund", methods=["POST"])
@admin_required
def api_process_refund(payment_id):
    """Admin endpoint to process order refund with reconciliation."""
    payment = db.session.get(Payment, payment_id)
    if not payment:
        return jsonify({"success": False, "message": "Payment record not found."}), 404

    data = request.get_json() or {}
    refund_reason = data.get("reason", "Cancelled order refund processed by administrator.")

    payment.status = "REFUNDED"
    if payment.order:
        payment.order.payment_status = "REFUNDED"
        payment.order.status = "REFUNDED"

        # Notify customer
        notif = Notification(
            user_id=payment.order.user_id,
            title="Refund Processed",
            message=f"A refund of ₹{payment.amount:.2f} for Order {payment.order.order_number} has been processed.",
            category="order",
            link_url=f"/order/{payment.order.order_number}"
        )
        db.session.add(notif)

    pe = PaymentEvent(
        payment_id=payment.id,
        event_type="refund.processed",
        payload_json=json.dumps({"reason": refund_reason, "amount": payment.amount}),
        signature=f"REFUND-{uuid.uuid4().hex[:8]}",
        is_processed=True,
        created_at=get_utc_now()
    )
    db.session.add(pe)

    log_audit_event(
        action="REFUND_PROCESSED",
        target_type="Payment",
        target_id=payment.transaction_ref,
        details=f"Refund of ₹{payment.amount:.2f} processed. Reason: {refund_reason}",
        user_id=session.get("user_id"),
        ip_address=request.remote_addr
    )

    db.session.commit()

    try:
        if payment.order and payment.order.user_id:
            dispatch_notification_event(
                event_type="REFUND_PROCESSED",
                user_id=payment.order.user_id,
                event_key=f"REFUND_PROCESSED:{payment.id}",
                variables={
                    "ref": payment.order.order_number,
                    "amount": f"{payment.amount:.2f}",
                },
                entity_type="Payment",
                entity_id=str(payment.id),
                link_url=f"/order/{payment.order.order_number}",
                recipient_phone=payment.order.customer_phone,
                create_in_app=False,
            )
    except Exception as notif_err:
        app.logger.warning("Refund notification error: %s", notif_err)

    return jsonify({
        "success": True,
        "message": f"Refund of ₹{payment.amount:.2f} processed successfully.",
        "payment": payment.to_dict()
    })

# -----------------------------------------------------------------------------
# HOMEPAGE & CORE VIEW ROUTES (PRESERVED & ENHANCED)
# -----------------------------------------------------------------------------
def _extract_location_filters():
    user_lat = request.args.get("lat")
    user_lng = request.args.get("lng")
    locality = (request.args.get("locality") or "").strip()
    radius_raw = request.args.get("radius")
    try:
        user_lat = float(user_lat) if user_lat else None
        user_lng = float(user_lng) if user_lng else None
    except (TypeError, ValueError):
        user_lat, user_lng = None, None
    try:
        selected_radius = int(radius_raw) if radius_raw else None
    except (TypeError, ValueError):
        selected_radius = None
    return user_lat, user_lng, locality, selected_radius


def _compute_distance_map(items, user_lat, user_lng):
    ref_lat = user_lat if user_lat is not None else SILIGURI_DEFAULT_COORDS["lat"]
    ref_lng = user_lng if user_lng is not None else SILIGURI_DEFAULT_COORDS["lng"]
    distances = {}
    for item in items:
        d = calculate_haversine_distance(ref_lat, ref_lng, item.latitude, item.longitude)
        distances[item.id] = round(d, 1) if d is not None else getattr(item, "distance_km", None)
    return distances


@app.route("/")
def index():
    """Super App Homepage: Search-first hero, quick-commerce categories, featured medicines, doctors, labs."""
    user_lat, user_lng, locality, selected_radius = _extract_location_filters()
    selected_locality = locality or "Sevoke Road"
    effective_radius = selected_radius or 10

    # Featured Medicines from database
    featured_medicines = Product.query.filter_by(is_active=True).limit(8).all()

    # Map & discovery pools
    all_map_doctors = Doctor.query.filter_by(verification_status=True).all()
    all_map_hospitals = Hospital.query.filter_by(verification_status=True).all()
    all_map_pharmacies = Pharmacy.query.filter_by(is_active=True).all()

    nearby_pharmacies = all_map_pharmacies[:6]
    featured_doctors = all_map_doctors[:4]
    hospitals_list = all_map_hospitals[:6]
    all_doctors = all_map_doctors[:6]
    popular_tests = LabTest.query.filter_by(is_active=True).limit(6).all()

    doctor_distances = _compute_distance_map(all_map_doctors, user_lat, user_lng)
    hospital_distances = _compute_distance_map(all_map_hospitals, user_lat, user_lng)
    pharmacy_distances = _compute_distance_map(all_map_pharmacies, user_lat, user_lng)

    map_markers_payload = {
        "doctors": [d.to_dict(user_lat, user_lng) for d in all_map_doctors],
        "hospitals": [h.to_dict(user_lat, user_lng) for h in all_map_hospitals],
        "pharmacies": [p.to_dict(user_lat, user_lng) for p in all_map_pharmacies],
    }

    return render_template(
        "index.html",
        active_page="home",
        user_lat=user_lat,
        user_lng=user_lng,
        locality=selected_locality,
        selected_locality=selected_locality,
        selected_radius=effective_radius,
        featured_medicines=featured_medicines,
        nearby_pharmacies=nearby_pharmacies,
        pharmacies=nearby_pharmacies,
        featured_doctors=featured_doctors,
        doctors=all_doctors,
        hospitals=hospitals_list,
        popular_tests=popular_tests,
        doctor_distances=doctor_distances,
        hospital_distances=hospital_distances,
        pharmacy_distances=pharmacy_distances,
        map_markers_json=json.dumps(map_markers_payload)
    )

@app.route("/doctors")
def doctors():
    """Doctor discovery and appointment listings page."""
    specialty = request.args.get("specialty", "").strip()
    query = (request.args.get("q") or request.args.get("query") or "").strip()
    sort_by = request.args.get("sort", "distance_asc").strip() or "distance_asc"
    user_lat, user_lng, locality, selected_radius = _extract_location_filters()

    q = Doctor.query.filter_by(verification_status=True)
    if specialty:
        q = q.filter(Doctor.specialty.ilike(f"%{specialty}%"))
    if locality and locality.lower() not in ("siliguri", "all siliguri", "current location"):
        q = q.filter(Doctor.locality.ilike(f"%{locality}%"))
    if query:
        q = q.filter(
            (Doctor.name.ilike(f"%{query}%")) |
            (Doctor.specialty.ilike(f"%{query}%")) |
            (Doctor.clinic_name.ilike(f"%{query}%")) |
            (Doctor.locality.ilike(f"%{query}%"))
        )

    doctor_list = q.all()
    doctor_distances = _compute_distance_map(doctor_list, user_lat, user_lng)

    if selected_radius:
        doctor_list = [
            d for d in doctor_list
            if (doctor_distances.get(d.id) is None) or (doctor_distances[d.id] <= selected_radius)
        ]

    doctor_list.sort(key=lambda d: doctor_distances.get(d.id) if doctor_distances.get(d.id) is not None else 999.0)

    specialties = [
        "General Physician", "Cardiologist", "Dermatologist", "Dentist",
        "Pediatrician", "Eye Specialist", "Orthopedic Surgeon", "ENT Specialist",
        "Gynecologist & Obstetrician", "Urologist", "Neurosurgeon", "Dietitian & Nutritionist"
    ]

    return render_template(
        "doctors.html",
        active_page="doctors",
        doctors=doctor_list,
        doctor_distances=doctor_distances,
        specialties=specialties,
        selected_specialty=specialty,
        selected_locality=locality,
        selected_radius=selected_radius,
        current_sort=sort_by,
        search_query=query,
        query=query,
        user_lat=user_lat,
        user_lng=user_lng
    )

@app.route("/doctor/<int:doctor_id>")
def doctor_details(doctor_id):
    """Detailed view and appointment booking page for a doctor."""
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        abort(404)
    user_lat, user_lng, _, _ = _extract_location_filters()
    ref_lat = user_lat if user_lat is not None else SILIGURI_DEFAULT_COORDS["lat"]
    ref_lng = user_lng if user_lng is not None else SILIGURI_DEFAULT_COORDS["lng"]
    doctor_distance = calculate_haversine_distance(ref_lat, ref_lng, doctor.latitude, doctor.longitude)
    similar_doctors = Doctor.query.filter(
        Doctor.id != doctor.id,
        Doctor.verification_status == True,
        Doctor.specialty == doctor.specialty
    ).limit(4).all()
    return render_template(
        "doctor_details.html",
        active_page="doctors",
        doctor=doctor,
        similar_doctors=similar_doctors,
        doctor_distance=doctor_distance,
        current_distance=doctor_distance,
        user_lat=user_lat,
        user_lng=user_lng
    )

@app.route("/hospitals")
def hospitals():
    """24/7 Hospitals and emergency trauma centers in Siliguri."""
    query = (request.args.get("q") or request.args.get("query") or "").strip()
    user_lat, user_lng, locality, selected_radius = _extract_location_filters()
    hosp_query = Hospital.query.filter_by(verification_status=True)
    if locality and locality.lower() not in ("siliguri", "all siliguri"):
        hosp_query = hosp_query.filter(Hospital.locality.ilike(f"%{locality}%"))
    if query:
        hosp_query = hosp_query.filter(
            (Hospital.name.ilike(f"%{query}%")) |
            (Hospital.category.ilike(f"%{query}%")) |
            (Hospital.address.ilike(f"%{query}%")) |
            (Hospital.locality.ilike(f"%{query}%"))
        )
    hospitals_list = hosp_query.all()
    hospital_distances = _compute_distance_map(hospitals_list, user_lat, user_lng)
    if selected_radius:
        hospitals_list = [
            h for h in hospitals_list
            if (hospital_distances.get(h.id) is None) or (hospital_distances[h.id] <= selected_radius)
        ]
    hospitals_list.sort(key=lambda h: hospital_distances.get(h.id) if hospital_distances.get(h.id) is not None else 999.0)
    return render_template(
        "hospitals.html",
        active_page="hospitals",
        hospitals=hospitals_list,
        hospital_distances=hospital_distances,
        query=query,
        selected_locality=locality,
        selected_radius=selected_radius,
        user_lat=user_lat,
        user_lng=user_lng
    )

@app.route("/pharmacies")
def pharmacies():
    """Siliguri verified pharmacies and real-time inventory discovery."""
    query = (request.args.get("q") or request.args.get("query") or "").strip()
    user_lat, user_lng, locality, selected_radius = _extract_location_filters()

    p_query = Pharmacy.query.filter_by(is_active=True, verification_status=True)
    if locality and locality.lower() not in ("siliguri", "all siliguri"):
        p_query = p_query.filter(Pharmacy.locality.ilike(f"%{locality}%"))
    if query:
        matching_inv_pharmacy_ids = [
            pi.pharmacy_id for pi in PharmacyInventory.query.join(Product).filter(
                Product.name.ilike(f"%{query}%") | Product.generic_name.ilike(f"%{query}%")
            ).all()
        ]
        p_query = p_query.filter(
            (Pharmacy.name.ilike(f"%{query}%")) |
            (Pharmacy.address.ilike(f"%{query}%")) |
            (Pharmacy.locality.ilike(f"%{query}%")) |
            (Pharmacy.id.in_(matching_inv_pharmacy_ids) if matching_inv_pharmacy_ids else False)
        )
    pharmacies_list = p_query.all()
    pharmacy_distances = _compute_distance_map(pharmacies_list, user_lat, user_lng)
    if selected_radius:
        pharmacies_list = [
            p for p in pharmacies_list
            if (pharmacy_distances.get(p.id) is None) or (pharmacy_distances[p.id] <= selected_radius)
        ]
    pharmacies_list.sort(key=lambda p: pharmacy_distances.get(p.id) if pharmacy_distances.get(p.id) is not None else 999.0)
    return render_template(
        "pharmacies.html",
        active_page="pharmacies",
        pharmacies=pharmacies_list,
        pharmacy_distances=pharmacy_distances,
        query=query,
        selected_locality=locality,
        selected_radius=selected_radius,
        user_lat=user_lat,
        user_lng=user_lng
    )

@app.route("/ai-assistant")
def ai_assistant():
    """AI Specialty Triage and Healthcare Navigation Assistant."""
    return render_template("ai_assistant.html", active_page="ai_assistant")

@app.route("/dashboard")
def dashboard():
    """Unified patient dashboard: Orders, Appointments, Lab Bookings, Prescriptions, Addresses, Favourites, and Support Tickets."""
    user_id = session.get("user_id")
    if user_id:
        user = db.session.get(User, user_id)
        user_orders = Order.query.filter_by(user_id=user_id).order_by(Order.created_at.desc()).all()
        user_appointments = Appointment.query.filter_by(user_id=user_id).order_by(Appointment.appointment_date.desc()).all()
        user_lab_bookings = LabBooking.query.filter_by(user_id=user_id).order_by(LabBooking.created_at.desc()).all()
        user_prescriptions = Prescription.query.filter_by(user_id=user_id).order_by(Prescription.uploaded_at.desc()).all()
        user_addresses = Address.query.filter_by(user_id=user_id).all()
        user_complaints = Complaint.query.filter_by(user_id=user_id).order_by(Complaint.created_at.desc()).all()
        fav_records = Favorite.query.filter_by(user_id=user_id).all()
        fav_p_ids = [f.item_id for f in fav_records if f.item_type == 'product']
        fav_d_ids = [f.item_id for f in fav_records if f.item_type == 'doctor']
        favorite_products = Product.query.filter(Product.id.in_(fav_p_ids)).all() if fav_p_ids else []
        favorite_doctors = Doctor.query.filter(Doctor.id.in_(fav_d_ids)).all() if fav_d_ids else []
    else:
        user = User.query.filter_by(role='patient').first()
        user_orders = Order.query.order_by(Order.created_at.desc()).limit(3).all() if user else []
        user_appointments = Appointment.query.order_by(Appointment.appointment_date.desc()).limit(3).all() if user else []
        user_lab_bookings = LabBooking.query.order_by(LabBooking.created_at.desc()).limit(3).all() if user else []
        user_prescriptions = Prescription.query.order_by(Prescription.uploaded_at.desc()).limit(3).all() if user else []
        user_addresses = Address.query.limit(2).all() if user else []
        user_complaints = Complaint.query.order_by(Complaint.created_at.desc()).limit(2).all() if user else []
        favorite_products = Product.query.limit(2).all() if user else []
        favorite_doctors = Doctor.query.limit(2).all() if user else []

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        user=user,
        patient=user,
        orders=user_orders,
        appointments=user_appointments,
        lab_bookings=user_lab_bookings,
        prescriptions=user_prescriptions,
        addresses=user_addresses,
        complaints=user_complaints,
        favorite_products=favorite_products,
        favorite_doctors=favorite_doctors
    )

# -----------------------------------------------------------------------------
# AUTHENTICATION: LOGIN, REGISTER, LOGOUT
# -----------------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
@limiter.limit("12 per minute", methods=["POST"])
def login():
    """Patient and staff sign in with rate limiting, lockout protection, and session fixation guard."""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        raw_next = request.form.get("next") or ""
        next_url = raw_next if is_safe_redirect_url(raw_next) else url_for("dashboard")

        user = User.query.filter_by(email=email).first()
        locked, secs_left = is_account_locked(user)
        if locked:
            mins = max(1, (secs_left + 59) // 60)
            flash(f"Account temporarily locked due to failed login attempts. Try again in {mins} minute(s).", "danger")
            return render_template("login.html", active_page="login"), 429

        if user and user.check_password(password):
            clear_login_failures(user)
            cart_session_id = session.get("cart_session_id")
            # Prevent session fixation by clearing old session state before assigning identity
            session.clear()
            session.permanent = True
            session["user_id"] = user.id
            session["user_role"] = user.role
            session["user_name"] = user.name

            # Merge session cart into persistent user cart
            if cart_session_id:
                guest_cart = Cart.query.filter_by(session_id=cart_session_id).first()
                if guest_cart and guest_cart.items:
                    user_cart = Cart.query.filter_by(user_id=user.id).first()
                    if not user_cart:
                        guest_cart.user_id = user.id
                        guest_cart.session_id = None
                    else:
                        for item in guest_cart.items:
                            existing = CartItem.query.filter_by(
                                cart_id=user_cart.id, product_id=item.product_id, pharmacy_id=item.pharmacy_id
                            ).first()
                            if existing:
                                existing.quantity += item.quantity
                            else:
                                item.cart_id = user_cart.id
                        db.session.delete(guest_cart)
                    db.session.commit()

            flash(f"Welcome back, {user.name}!", "success")
            if user.role == "admin":
                return redirect(url_for("admin"))
            elif user.role == "pharmacy_staff":
                return redirect(url_for("pharmacy_dashboard"))
            elif user.role == "delivery_operator":
                return redirect(url_for("delivery_dashboard"))
            elif user.role == "healthcare_provider":
                return redirect(url_for("provider_dashboard"))
            return redirect(next_url)
        else:
            if user:
                record_failed_login(user)
            flash("Invalid email address or password. Please try again.", "danger")

    return render_template("login.html", active_page="login")

@app.route("/register", methods=["GET", "POST"])
def register():
    """Patient account registration."""
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        phone = (request.form.get("phone") or "").strip()
        password = request.form.get("password") or ""
        blood_group = request.form.get("blood_group", "Not Specified")

        if not name or not email or not password or not phone:
            flash("All fields are required.", "warning")
            return render_template("register.html", active_page="register")

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists. Please sign in.", "info")
            return redirect(url_for("login"))

        user = User(
            name=name,
            email=email,
            phone=phone,
            role="patient",
            blood_group=blood_group
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        # Record explicit notification consent from registration form
        consent_raw = (request.form.get("notification_consent") or "").strip().lower()
        notification_consent = consent_raw in ("on", "true", "1", "yes")
        pref = NotificationPreference(
            user_id=user.id,
            verified_phone=normalize_phone(phone),
            whatsapp_enabled=notification_consent,
            sms_enabled=notification_consent,
            sms_fallback_enabled=True,
            in_app_enabled=True,
            consent_given=notification_consent,
            consent_timestamp=get_utc_now() if notification_consent else None,
            consent_source="registration_form" if notification_consent else "registration_declined",
        )
        db.session.add(pref)
        db.session.commit()

        if notification_consent:
            try:
                dispatch_notification_event(
                    event_type="REGISTRATION_SUCCESS",
                    user_id=user.id,
                    event_key=f"REGISTRATION_SUCCESS:{user.id}",
                    variables={"patient_name": user.name},
                    entity_type="User",
                    entity_id=str(user.id),
                    link_url="/dashboard",
                    recipient_phone=user.phone,
                    create_in_app=True,
                )
            except Exception as notif_err:
                app.logger.warning("Registration notification error: %s", notif_err)

        session["user_id"] = user.id
        session["user_role"] = user.role
        session["user_name"] = user.name

        flash("Account created successfully! Welcome to MediNear AI.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html", active_page="register")

@app.route("/logout")
def logout():
    """Session sign-out."""
    session.clear()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("index"))


@app.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("6 per minute", methods=["POST"])
def forgot_password():
    """Issues a time-limited password reset token via configured email service (never reveals account existence)."""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if user:
            token = generate_password_reset_token(user, app.secret_key)
            reset_link = url_for("reset_password", token=token, _external=True)
            send_email_notification(
                to_email=user.email,
                subject="MediNear AI — Password Reset Request",
                body_text=(
                    f"Hello {user.name},\n\n"
                    f"Use this secure link within 30 minutes to reset your MediNear AI password:\n"
                    f"{reset_link}\n\n"
                    f"If you did not request this, ignore this email."
                ),
            )
            log_audit_event(
                action="PASSWORD_RESET_REQUESTED",
                target_type="User",
                target_id=user.id,
                details="Password reset link generated and queued.",
                user_id=user.id,
                ip_address=request.remote_addr,
            )
            db.session.commit()
        flash("If an account exists for that email, a password reset link has been sent.", "info")
        return redirect(url_for("login"))
    return render_template("forgot_password.html", active_page="login")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("6 per minute", methods=["POST"])
def reset_password(token):
    """Validates password reset token and updates password hash securely."""
    user = verify_password_reset_token(token, app.secret_key)
    if not user:
        flash("This password reset link is invalid or has expired.", "danger")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "warning")
            return render_template("reset_password.html", token=token, active_page="login")
        if password != confirm:
            flash("Passwords do not match.", "warning")
            return render_template("reset_password.html", token=token, active_page="login")
        user.set_password(password)
        clear_login_failures(user)
        db.session.commit()
        flash("Your password has been updated. Please sign in.", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html", token=token, active_page="login")

# -----------------------------------------------------------------------------
# STATIC INFORMATIONAL PAGES
# -----------------------------------------------------------------------------
@app.route("/about")
def about():
    return render_template("about.html", active_page="about")

@app.route("/contact")
def contact():
    return render_template("contact.html", active_page="contact")

@app.route("/privacy")
def privacy():
    return render_template("privacy.html", active_page="privacy")

@app.route("/disclaimer")
def disclaimer():
    return render_template("disclaimer.html", active_page="disclaimer")


# -----------------------------------------------------------------------------
# DOCTOR & APPOINTMENT API ENDPOINTS (PRESERVED FOR BACKEND TESTS)
# -----------------------------------------------------------------------------
@app.route("/api/doctors")
def api_doctors():
    """Returns doctors with optional specialty, query, and radius filtering."""
    specialty = request.args.get("specialty")
    locality = request.args.get("locality")
    query = request.args.get("query", "").strip()
    lat_val = request.args.get("lat")
    lng_val = request.args.get("lng")
    radius_val = request.args.get("radius")

    try:
        user_lat = float(lat_val) if lat_val else None
        user_lng = float(lng_val) if lng_val else None
        radius_km = float(radius_val) if radius_val else None
    except (ValueError, TypeError):
        user_lat, user_lng, radius_km = None, None, None

    q = Doctor.query.filter_by(verification_status=True)
    if specialty:
        q = q.filter(Doctor.specialty.ilike(f"%{specialty}%"))
    if locality:
        q = q.filter(Doctor.locality.ilike(f"%{locality}%"))
    if query:
        q = q.filter(
            (Doctor.name.ilike(f"%{query}%")) |
            (Doctor.specialty.ilike(f"%{query}%")) |
            (Doctor.clinic_name.ilike(f"%{query}%"))
        )

    doctors_list = q.all()

    if user_lat is not None and user_lng is not None:
        filtered = []
        for doc in doctors_list:
            dist = calculate_haversine_distance(user_lat, user_lng, doc.latitude, doc.longitude)
            if radius_km is None or (dist is not None and dist <= radius_km):
                filtered.append(doc)
        filtered.sort(key=lambda d: calculate_haversine_distance(user_lat, user_lng, d.latitude, d.longitude) or 999.0)
        doctors_list = filtered

    return jsonify({
        "success": True,
        "count": len(doctors_list),
        "doctors": [d.to_dict(user_lat, user_lng) for d in doctors_list]
    })

@app.route("/api/hospitals")
def api_hospitals():
    """Returns hospitals in Siliguri."""
    hospitals = Hospital.query.filter_by(verification_status=True).all()
    return jsonify({
        "success": True,
        "count": len(hospitals),
        "hospitals": [h.to_dict() for h in hospitals]
    })

@app.route("/api/pharmacies")
def api_pharmacies():
    """Returns active verified pharmacies."""
    pharmacies = Pharmacy.query.filter_by(is_active=True, verification_status=True).all()
    return jsonify({
        "success": True,
        "count": len(pharmacies),
        "pharmacies": [p.to_dict() for p in pharmacies]
    })

@app.route("/api/appointments/request", methods=["POST"])
def api_request_appointment():
    """Creates doctor appointment with slot uniqueness constraint and rigorous input validation."""
    data = request.get_json() or {}
    doctor_id = data.get("doctor_id")
    patient_name = (data.get("patient_name") or "").strip()
    patient_phone = (data.get("patient_phone") or "").strip()
    appointment_date = data.get("appointment_date") or data.get("date")
    time_slot = data.get("time_slot")
    mode = data.get("mode", "In-Person Clinic Visit")

    if not doctor_id:
        return jsonify({"success": False, "message": "Doctor ID is required."}), 400

    if not patient_name or not patient_phone or not appointment_date or not time_slot:
        return jsonify({"success": False, "message": "All appointment booking fields are required."}), 400

    # 10-digit Indian phone validation
    clean_phone = re.sub(r"\D", "", patient_phone)
    if len(clean_phone) != 10:
        return jsonify({"success": False, "message": "Please enter a valid 10-digit mobile contact number."}), 400

    # Date validation: cannot be in past
    try:
        booking_dt = datetime.strptime(str(appointment_date), "%Y-%m-%d").date()
        if booking_dt < date.today():
            return jsonify({"success": False, "message": "Appointment date cannot be in the past."}), 400
    except ValueError:
        return jsonify({"success": False, "message": "Invalid date format. Expected YYYY-MM-DD."}), 400

    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        return jsonify({"success": False, "message": "Doctor not found."}), 404

    # Duplicate slot check
    existing = Appointment.query.filter_by(
        doctor_id=doctor.id, appointment_date=str(appointment_date), time_slot=time_slot
    ).first()
    if existing and existing.status != "Cancelled":
        return jsonify({
            "success": False,
            "error": "SLOT_UNAVAILABLE",
            "message": f"This appointment slot ({time_slot} on {appointment_date}) is already booked with {doctor.name}."
        }), 409

    booking_ref = f"APT-{random.randint(1000, 9999)}"
    user_id = session.get("user_id")

    appointment = Appointment(
        booking_ref=booking_ref,
        user_id=user_id,
        doctor_id=doctor.id,
        patient_name=patient_name,
        patient_phone=patient_phone,
        patient_email=data.get("patient_email", ""),
        appointment_date=str(appointment_date),
        time_slot=time_slot,
        mode=mode,
        symptoms=data.get("symptoms", ""),
        fee=f"₹{doctor.consultation_fee}" if doctor.consultation_fee else "₹500",
        status="Confirmed",
        created_at=get_utc_now()
    )
    db.session.add(appointment)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "SLOT_UNAVAILABLE",
            "message": f"This appointment slot ({time_slot} on {appointment_date}) is already booked."
        }), 409

    try:
        if user_id:
            dispatch_notification_event(
                event_type="APPOINTMENT_BOOKED",
                user_id=user_id,
                event_key=f"APPOINTMENT_BOOKED:{booking_ref}",
                variables={
                    "doctor_name": doctor.name,
                    "date": str(appointment_date),
                    "time_slot": time_slot,
                    "ref": booking_ref,
                },
                entity_type="Appointment",
                entity_id=booking_ref,
                link_url="/dashboard",
                recipient_phone=patient_phone,
                create_in_app=True,
            )
    except Exception as notif_err:
        app.logger.warning("Appointment booking notification error: %s", notif_err)

    return jsonify({
        "success": True,
        "booking_ref": booking_ref,
        "appointment_id": booking_ref,
        "message": f"Appointment confirmed with {doctor.name} for {appointment_date} at {time_slot}.",
        "appointment": appointment.to_dict()
    }), 201

@app.route("/api/appointments/<booking_ref>/cancel", methods=["POST"])
def api_cancel_appointment(booking_ref):
    """Cancels doctor appointment with ownership access control."""
    apt = Appointment.query.filter_by(booking_ref=booking_ref).first()
    if not apt:
        return jsonify({"success": False, "message": "Appointment not found."}), 404

    user_id = session.get("user_id")
    user_role = session.get("user_role")

    # Access control: only the owning patient or admin can cancel
    if apt.user_id and user_id and apt.user_id != user_id and user_role != "admin":
        return jsonify({
            "success": False,
            "error": "UNAUTHORIZED_ACCESS",
            "message": "You are not authorized to cancel this appointment."
        }), 403

    apt.status = "Cancelled"
    db.session.commit()

    try:
        if apt.user_id:
            doc_name = apt.doctor.name if apt.doctor else "Doctor"
            dispatch_notification_event(
                event_type="APPOINTMENT_CANCELLED",
                user_id=apt.user_id,
                event_key=f"APPOINTMENT_CANCELLED:{booking_ref}",
                variables={
                    "doctor_name": doc_name,
                    "date": apt.appointment_date,
                    "ref": booking_ref,
                },
                entity_type="Appointment",
                entity_id=booking_ref,
                link_url="/dashboard",
                recipient_phone=apt.patient_phone,
                create_in_app=True,
            )
    except Exception as notif_err:
        app.logger.warning("Appointment cancel notification error: %s", notif_err)

    return jsonify({"success": True, "message": f"Appointment {booking_ref} cancelled successfully."})


@app.route("/api/appointments/<booking_ref>/reschedule", methods=["POST"])
@login_required
def api_reschedule_appointment(booking_ref):
    """Reschedules an appointment date/time slot and dispatches patient notification."""
    apt = Appointment.query.filter_by(booking_ref=booking_ref).first()
    if not apt:
        return jsonify({"success": False, "message": "Appointment not found."}), 404

    user_id = session.get("user_id")
    user_role = session.get("user_role")
    if apt.user_id and apt.user_id != user_id and user_role not in ("admin", "doctor"):
        return jsonify({"success": False, "message": "Unauthorized to reschedule this appointment."}), 403

    data = request.get_json() or {}
    new_date = (data.get("appointment_date") or "").strip()
    new_slot = (data.get("time_slot") or "").strip()
    if not new_date or not new_slot:
        return jsonify({"success": False, "message": "Both appointment_date and time_slot are required."}), 400

    try:
        datetime.strptime(str(new_date), "%Y-%m-%d")
    except ValueError:
        return jsonify({"success": False, "message": "Invalid date format. Expected YYYY-MM-DD."}), 400

    conflict = Appointment.query.filter_by(
        doctor_id=apt.doctor_id, appointment_date=str(new_date), time_slot=new_slot
    ).first()
    if conflict and conflict.id != apt.id and conflict.status != "Cancelled":
        return jsonify({"success": False, "message": "Selected slot is already booked."}), 409

    apt.appointment_date = str(new_date)
    apt.time_slot = new_slot
    apt.status = "Confirmed"
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"success": False, "message": "Selected slot is already booked."}), 409

    try:
        if apt.user_id:
            doc_name = apt.doctor.name if apt.doctor else "Doctor"
            dispatch_notification_event(
                event_type="APPOINTMENT_RESCHEDULED",
                user_id=apt.user_id,
                event_key=f"APPOINTMENT_RESCHEDULED:{booking_ref}:{new_date}:{new_slot}",
                variables={
                    "doctor_name": doc_name,
                    "date": str(new_date),
                    "time_slot": new_slot,
                    "ref": booking_ref,
                },
                entity_type="Appointment",
                entity_id=booking_ref,
                link_url="/dashboard",
                recipient_phone=apt.patient_phone,
                create_in_app=True,
            )
    except Exception as notif_err:
        app.logger.warning("Appointment reschedule notification error: %s", notif_err)

    return jsonify({
        "success": True,
        "booking_ref": booking_ref,
        "appointment_date": apt.appointment_date,
        "time_slot": apt.time_slot,
        "message": f"Appointment rescheduled to {new_date} at {new_slot}."
    })

# -----------------------------------------------------------------------------
# HEALTHCARE PROVIDER CONSOLE (DOCTOR PORTAL)
# -----------------------------------------------------------------------------
@app.route("/provider-dashboard")
@provider_required
def provider_dashboard():
    """
    Healthcare Provider Console:
    Allows verified doctors in Siliguri to review appointment schedules,
    manage consultation availability, view reported patient symptoms,
    and update appointment status (Confirm, Complete, Cancel).
    """
    user_id = session.get("user_id")
    current_user_obj = db.session.get(User, user_id)
    
    doctor = None
    if current_user_obj and current_user_obj.doctor_id:
        doctor = db.session.get(Doctor, current_user_obj.doctor_id)
    if not doctor:
        doctor = Doctor.query.first()

    appointments = []
    if doctor:
        appointments = Appointment.query.filter_by(doctor_id=doctor.id).order_by(
            Appointment.appointment_date.desc(), Appointment.time_slot.asc()
        ).all()

    upcoming_count = sum(1 for a in appointments if a.status in ["Confirmed", "Pending", "Pending Confirmation"])
    completed_count = sum(1 for a in appointments if a.status == "Completed")
    cancelled_count = sum(1 for a in appointments if a.status == "Cancelled")

    return render_template(
        "provider_dashboard.html",
        active_page="provider_dashboard",
        doctor=doctor,
        appointments=appointments,
        upcoming_count=upcoming_count,
        completed_count=completed_count,
        cancelled_count=cancelled_count
    )

@app.route("/api/provider/appointments/<int:apt_id>/status", methods=["POST"])
@provider_required
def api_provider_update_appointment_status(apt_id):
    """Healthcare provider endpoint to update appointment status with patient notification."""
    data = request.get_json() or {}
    status = data.get("status") # Confirmed, Completed, Cancelled
    notes = data.get("notes", "").strip()

    apt = db.session.get(Appointment, apt_id)
    if not apt:
        return jsonify({"success": False, "message": "Appointment record not found."}), 404

    old_status = apt.status
    apt.status = status
    if status == "Cancelled" and notes:
        apt.cancel_reason = notes

    log_audit_event(
        action=f"APPOINTMENT_{status.upper()}",
        target_type="Appointment",
        target_id=apt.booking_ref,
        details=f"Status changed from {old_status} to {status}. Notes: {notes}",
        user_id=session.get("user_id"),
        ip_address=request.remote_addr
    )

    if apt.user_id:
        notif = Notification(
            user_id=apt.user_id,
            title=f"Appointment {status}: Dr. {apt.doctor.name if apt.doctor else 'Doctor'}",
            message=f"Your consultation booking ({apt.booking_ref}) on {apt.appointment_date} at {apt.time_slot} has been marked as '{status}'. {notes}",
            category="appointment",
            link_url="/dashboard"
        )
        db.session.add(notif)

    db.session.commit()

    try:
        if apt.user_id and status in ("Confirmed", "Cancelled"):
            doc_name = apt.doctor.name if apt.doctor else "Doctor"
            ev_type = "APPOINTMENT_CONFIRMED" if status == "Confirmed" else "APPOINTMENT_CANCELLED"
            dispatch_notification_event(
                event_type=ev_type,
                user_id=apt.user_id,
                event_key=f"{ev_type}:{apt.booking_ref}:{status}",
                variables={
                    "doctor_name": doc_name,
                    "date": apt.appointment_date,
                    "time_slot": apt.time_slot,
                    "ref": apt.booking_ref,
                },
                entity_type="Appointment",
                entity_id=apt.booking_ref,
                link_url="/dashboard",
                recipient_phone=apt.patient_phone,
                create_in_app=False,
            )
    except Exception as notif_err:
        app.logger.warning("Provider status notification error: %s", notif_err)

    return jsonify({
        "success": True,
        "status": apt.status,
        "message": f"Appointment {apt.booking_ref} status updated to {status}."
    })

@app.route("/api/provider/profile/update", methods=["POST"])
@provider_required
def api_provider_update_profile():
    """Updates doctor consultation fee, availability info, and clinic details."""
    data = request.get_json() or {}
    user_id = session.get("user_id")
    current_user_obj = db.session.get(User, user_id)
    doctor = None
    if current_user_obj and current_user_obj.doctor_id:
        doctor = db.session.get(Doctor, current_user_obj.doctor_id)
    if not doctor:
        doctor = Doctor.query.first()

    if not doctor:
        return jsonify({"success": False, "message": "Doctor profile not found."}), 404

    if "consultation_fee" in data:
        try:
            doctor.consultation_fee = int(data["consultation_fee"])
        except (ValueError, TypeError):
            pass
    if "availability_info" in data:
        doctor.availability_info = str(data["availability_info"]).strip()
    if "available_today" in data:
        doctor.available_today = bool(data["available_today"])
    if "phone" in data:
        doctor.phone = str(data["phone"]).strip()
    if "about" in data:
        doctor.about = str(data["about"]).strip()

    log_audit_event(
        action="PROVIDER_PROFILE_UPDATE",
        target_type="Doctor",
        target_id=doctor.id,
        details=f"Doctor profile updated for {doctor.name}",
        user_id=user_id,
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": "Doctor practice profile updated successfully.",
        "doctor": doctor.to_dict()
    })

# -----------------------------------------------------------------------------
# ADMIN CONSOLE & OPERATIONAL ANALYTICS
# -----------------------------------------------------------------------------
@app.route("/admin")
@admin_required
def admin():
    """
    Administrator dashboard with real database aggregates:
    Orders by status, actual revenue, catalogue size, active pharmacies,
    low stock alerts, prescription review queue, and delivery assignments.
    """
    total_orders = Order.query.count()
    placed_orders = Order.query.filter_by(status="PLACED").count()
    accepted_orders = Order.query.filter_by(status="ACCEPTED").count()
    dispatched_orders = Order.query.filter_by(status="DISPATCHED").count()
    delivered_orders = Order.query.filter_by(status="DELIVERED").count()
    cancelled_orders = Order.query.filter_by(status="CANCELLED").count()

    # Real revenue from successful payments
    successful_payments = Payment.query.filter_by(status="SUCCESSFUL").all()
    total_revenue = round(sum(p.amount for p in successful_payments), 2)

    active_pharmacies = Pharmacy.query.filter_by(is_active=True).count()
    catalogue_size = Product.query.count()
    active_doctors = Doctor.query.count()
    total_appointments = Appointment.query.count()
    total_lab_bookings = LabBooking.query.count()

    # Low stock alerts (< 10 units)
    low_stock_records = PharmacyInventory.query.filter(
        PharmacyInventory.stock_quantity <= PharmacyInventory.reorder_threshold
    ).limit(15).all()

    # Prescription verification queue
    pending_rx = Prescription.query.filter_by(
        status="PENDING_VERIFICATION"
    ).order_by(Prescription.uploaded_at.desc()).limit(15).all()

    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(20).all()
    recent_events = OrderEvent.query.order_by(OrderEvent.created_at.desc()).limit(15).all()

    doctors_list = Doctor.query.all()
    hospitals_list = Hospital.query.all()
    pharmacies_list = Pharmacy.query.all()
    complaints_list = Complaint.query.order_by(Complaint.created_at.desc()).limit(20).all()
    users_list = User.query.order_by(User.created_at.desc()).limit(30).all()
    products_list = Product.query.order_by(Product.name.asc()).limit(30).all()
    audit_logs_list = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(30).all()
    payments_list = Payment.query.order_by(Payment.created_at.desc()).limit(20).all()

    ensure_default_templates()
    recent_message_logs = MessageLog.query.order_by(MessageLog.created_at.desc()).limit(40).all()
    notification_events = NotificationEvent.query.order_by(NotificationEvent.created_at.desc()).limit(30).all()
    notification_templates = NotificationTemplate.query.order_by(NotificationTemplate.event_type.asc()).all()
    total_msg_count = MessageLog.query.count()
    wa_sent_count = MessageLog.query.filter_by(channel="WHATSAPP").count()
    sms_sent_count = MessageLog.query.filter_by(channel="SMS").count()
    inapp_sent_count = MessageLog.query.filter_by(channel="IN_APP").count()
    delivered_msg_count = MessageLog.query.filter(MessageLog.delivery_status.in_(["SENT", "DELIVERED", "READ"])).count()
    failed_msg_count = MessageLog.query.filter_by(delivery_status="FAILED").count()
    wa_cfg = get_whatsapp_config()
    sms_cfg = get_sms_config()
    msg_stats = {
        "total": total_msg_count,
        "whatsapp": wa_sent_count,
        "sms": sms_sent_count,
        "in_app": inapp_sent_count,
        "delivered": delivered_msg_count,
        "failed": failed_msg_count,
        "wa_provider": wa_cfg.get("provider"),
        "wa_configured": bool(wa_cfg.get("is_configured")),
        "sms_provider": sms_cfg.get("provider"),
        "sms_configured": bool(sms_cfg.get("is_configured")),
    }

    return render_template(
        "admin.html",
        active_page="admin",
        active_admin_tab=request.args.get("tab", "analytics"),
        doctors=doctors_list,
        doctors_list=doctors_list,
        hospitals=hospitals_list,
        pharmacies=pharmacies_list,
        total_orders=total_orders,
        placed_orders=placed_orders,
        accepted_orders=accepted_orders,
        dispatched_orders=dispatched_orders,
        delivered_orders=delivered_orders,
        cancelled_orders=cancelled_orders,
        total_revenue=total_revenue,
        active_pharmacies=active_pharmacies,
        catalogue_size=catalogue_size,
        active_doctors=active_doctors,
        total_appointments=total_appointments,
        total_lab_bookings=total_lab_bookings,
        low_stock_records=low_stock_records,
        pending_rx=pending_rx,
        recent_orders=recent_orders,
        recent_events=recent_events,
        complaints=complaints_list,
        complaints_list=complaints_list,
        users=users_list,
        users_list=users_list,
        products=products_list,
        products_list=products_list,
        audit_logs=audit_logs_list,
        audit_logs_list=audit_logs_list,
        payments=payments_list,
        payments_list=payments_list,
        msg_stats=msg_stats,
        recent_message_logs=recent_message_logs,
        notification_events=notification_events,
        notification_templates=notification_templates,
    )

@app.route("/api/admin/providers/<int:doctor_id>/toggle-status", methods=["POST"])
@admin_required
def api_admin_toggle_doctor_status(doctor_id):
    """Admin endpoint to toggle verification status of a doctor."""
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        return jsonify({"success": False, "message": "Doctor not found."}), 404
    doctor.verification_status = not doctor.verification_status

    log_audit_event(
        action="PROVIDER_STATUS_TOGGLE",
        target_type="Doctor",
        target_id=doctor.id,
        details=f"Verification status of {doctor.name} set to {doctor.verification_status}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({"success": True, "verification_status": doctor.verification_status, "message": "Provider status updated."})

@app.route("/api/admin/providers/add", methods=["POST"])
@admin_required
def api_admin_add_doctor():
    """Admin endpoint to register a new doctor."""
    data = request.get_json() or {}
    doctor = Doctor(
        name=data.get("name", "Dr. New Provider"),
        specialty=data.get("specialty", "General Physician"),
        qualifications=data.get("qualifications", "MBBS"),
        clinic_name=data.get("clinic_name", "Siliguri Medical Clinic"),
        clinic_address=data.get("clinic_address", data.get("locality", "Sevoke Road")),
        locality=data.get("locality", "Sevoke Road"),
        city=data.get("city", "Siliguri"),
        consultation_fee=int(data.get("consultation_fee", 500)),
        verification_status=bool(data.get("verification_status", True)),
        latitude=float(data.get("latitude", 26.7360)),
        longitude=float(data.get("longitude", 88.4325)),
        is_sample_data=False,
        demo_data_flag=False
    )
    db.session.add(doctor)

    log_audit_event(
        action="PROVIDER_REGISTERED",
        target_type="Doctor",
        target_id=doctor.name,
        details=f"Registered {doctor.name} ({doctor.specialty})",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({"success": True, "doctor": doctor.to_dict(), "message": "New doctor added successfully."}), 201

@app.route("/api/admin/providers/<int:doctor_id>/update", methods=["POST"])
@admin_required
def api_admin_update_doctor(doctor_id):
    """Admin endpoint to update provider details."""
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        return jsonify({"success": False, "message": "Doctor not found."}), 404
    data = request.get_json() or {}
    if "consultation_fee" in data:
        doctor.consultation_fee = int(data["consultation_fee"])
    if "verification_status" in data:
        doctor.verification_status = bool(data["verification_status"])
    if "name" in data:
        doctor.name = data["name"]
    if "specialty" in data:
        doctor.specialty = data["specialty"]
    if "qualifications" in data:
        doctor.qualifications = data["qualifications"]
    if "clinic_name" in data:
        doctor.clinic_name = data["clinic_name"]
    if "locality" in data:
        doctor.locality = data["locality"]

    log_audit_event(
        action="PROVIDER_UPDATED",
        target_type="Doctor",
        target_id=doctor.id,
        details=f"Updated details for {doctor.name}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({"success": True, "doctor": doctor.to_dict(), "message": "Doctor profile updated."}), 200

@app.route("/api/admin/providers/<int:doctor_id>/delete", methods=["POST"])
@admin_required
def api_admin_delete_doctor(doctor_id):
    """Admin endpoint to delete a doctor."""
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        return jsonify({"success": False, "message": "Doctor not found."}), 404
    name = doctor.name
    db.session.delete(doctor)

    log_audit_event(
        action="PROVIDER_DELETED",
        target_type="Doctor",
        target_id=doctor_id,
        details=f"Deleted doctor record {name}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({"success": True, "message": "Doctor deleted successfully."}), 200

# -----------------------------------------------------------------------------
# ADMIN USER, ROLE & CATALOGUE MODERATION APIS
# -----------------------------------------------------------------------------
@app.route("/api/admin/users")
@admin_required
def api_admin_list_users():
    """Lists registered system users and assigned roles."""
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify({
        "success": True,
        "count": len(users),
        "users": [u.to_dict() for u in users]
    })

@app.route("/api/admin/users/<int:user_id>/role", methods=["POST"])
@admin_required
def api_admin_update_user_role(user_id):
    """Admin endpoint to update user roles with audit trail."""
    target_user = db.session.get(User, user_id)
    if not target_user:
        return jsonify({"success": False, "message": "User not found."}), 404

    data = request.get_json() or {}
    new_role = data.get("role", "").strip()
    valid_roles = ["patient", "pharmacy_staff", "healthcare_provider", "delivery_operator", "admin"]
    if new_role not in valid_roles:
        return jsonify({"success": False, "message": f"Invalid role. Must be one of: {', '.join(valid_roles)}"}), 400

    old_role = target_user.role
    target_user.role = new_role

    log_audit_event(
        action="USER_ROLE_CHANGED",
        target_type="User",
        target_id=target_user.id,
        details=f"User {target_user.email} role changed from {old_role} to {new_role}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": f"User {target_user.name} role updated to {new_role}.",
        "user": target_user.to_dict()
    })

@app.route("/api/admin/products/add", methods=["POST"])
@admin_required
def api_admin_add_product():
    """Admin endpoint to add a new medicine to the master catalogue."""
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    generic_name = (data.get("generic_name") or "").strip()
    brand = (data.get("brand") or "MediNear Standard").strip() or "MediNear Standard"
    category = (data.get("category") or "Fever & Pain Relief").strip()

    if not name or not generic_name:
        return jsonify({"success": False, "message": "Medicine name and generic composition are required."}), 400

    try:
        raw_price = data.get("selling_price", data.get("price", 90.0))
        selling_price = float(raw_price)
        base_mrp = float(data.get("base_mrp", selling_price))
        initial_stock = int(data.get("initial_stock", data.get("stock", 50)))
    except (ValueError, TypeError):
        base_mrp, selling_price, initial_stock = 100.0, 90.0, 50

    sku = f"MED-{uuid.uuid4().hex[:8].upper()}"
    product = Product(
        sku=sku,
        name=name,
        generic_name=generic_name,
        brand=brand,
        manufacturer=data.get("manufacturer", "Reputed Pharmaceutical"),
        category=category,
        dosage_form=data.get("dosage_form", "Tablet"),
        pack_size=data.get("pack_size", "Strip of 10"),
        description=data.get("description", "Quality verified medicine."),
        base_mrp=base_mrp,
        selling_price=selling_price,
        discount_percent=round((1 - selling_price / base_mrp) * 100) if base_mrp > selling_price else 0,
        is_prescription_required=bool(data.get("is_prescription_required", False)),
        is_active=True,
        created_at=get_utc_now()
    )
    db.session.add(product)
    db.session.flush()

    # Automatically seed inventory at Pharmacy 1 & 2
    pharmacies = Pharmacy.query.limit(2).all()
    for ph in pharmacies:
        pi = PharmacyInventory(
            pharmacy_id=ph.id,
            product_id=product.id,
            stock_quantity=initial_stock,
            reserved_quantity=0,
            unit_price=selling_price,
            is_available=True,
            reorder_threshold=10,
            last_restocked_at=get_utc_now(),
            updated_at=get_utc_now()
        )
        db.session.add(pi)

    log_audit_event(
        action="PRODUCT_ADDED",
        target_type="Product",
        target_id=product.id,
        details=f"Added '{name}' ({generic_name}) under category {category}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": f"Product '{name}' added to catalogue with stock in partner pharmacies.",
        "product": product.to_dict()
    }), 201

@app.route("/api/admin/products/<int:product_id>/update", methods=["POST"])
@admin_required
def api_admin_update_product(product_id):
    """Admin endpoint to update medicine catalogue details."""
    prod = db.session.get(Product, product_id)
    if not prod:
        return jsonify({"success": False, "message": "Product not found."}), 404

    data = request.get_json() or {}
    if "name" in data:
        prod.name = data["name"].strip()
    if "generic_name" in data:
        prod.generic_name = data["generic_name"].strip()
    if "category" in data:
        prod.category = data["category"].strip()
    if "selling_price" in data or "price" in data:
        new_price = float(data.get("selling_price", data.get("price")))
        prod.selling_price = new_price
        for inv in prod.inventories:
            inv.unit_price = new_price
    if "stock" in data or "initial_stock" in data:
        new_stock = max(0, int(data.get("stock", data.get("initial_stock"))))
        if prod.inventories:
            prod.inventories[0].stock_quantity = new_stock
            for extra_inv in prod.inventories[1:]:
                extra_inv.stock_quantity = 0
    if "base_mrp" in data:
        prod.base_mrp = float(data["base_mrp"])
    if "is_prescription_required" in data:
        prod.is_prescription_required = bool(data["is_prescription_required"])
    if "is_active" in data:
        prod.is_active = bool(data["is_active"])

    log_audit_event(
        action="PRODUCT_UPDATED",
        target_type="Product",
        target_id=prod.id,
        details=f"Updated catalogue item {prod.name}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({"success": True, "message": "Product updated successfully.", "product": prod.to_dict()})

@app.route("/api/admin/products/<int:product_id>/delete", methods=["POST"])
@admin_required
def api_admin_delete_product(product_id):
    """Admin endpoint to deactivate product from catalogue."""
    prod = db.session.get(Product, product_id)
    if not prod:
        return jsonify({"success": False, "message": "Product not found."}), 404

    prod.is_active = False

    log_audit_event(
        action="PRODUCT_DEACTIVATED",
        target_type="Product",
        target_id=prod.id,
        details=f"Deactivated product {prod.name}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({"success": True, "message": f"Product '{prod.name}' deactivated from catalogue."})

@app.route("/api/admin/pharmacies/<int:pharmacy_id>/toggle-status", methods=["POST"])
@admin_required
def api_admin_toggle_pharmacy_status(pharmacy_id):
    """Admin endpoint to toggle pharmacy partner status."""
    ph = db.session.get(Pharmacy, pharmacy_id)
    if not ph:
        return jsonify({"success": False, "message": "Pharmacy not found."}), 404

    ph.is_active = not ph.is_active
    ph.verification_status = ph.is_active

    log_audit_event(
        action="PHARMACY_STATUS_TOGGLE",
        target_type="Pharmacy",
        target_id=ph.id,
        details=f"Pharmacy {ph.name} active status set to {ph.is_active}",
        user_id=session["user_id"],
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "is_active": ph.is_active,
        "message": f"Pharmacy {ph.name} status updated."
    })

@app.route("/api/admin/audit-logs")
@admin_required
def api_admin_audit_logs():
    """Returns recent system audit logs for administrative traceability."""
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(50).all()
    return jsonify({
        "success": True,
        "count": len(logs),
        "audit_logs": [l.to_dict() for l in logs]
    })

# -----------------------------------------------------------------------------
# AI HEALTHCARE ASSISTANT & SUPER APP NAVIGATION ENGINE (MediNear AI 4.0)
# -----------------------------------------------------------------------------
@app.route("/api/ai-chat", methods=["POST"])
@limiter.limit("30 per minute")
def api_ai_chat():
    """
    Intelligent Healthcare Super-App AI Assistant:
    1. Red-Flag Emergency Triage (chest pain, stroke, breathing emergency).
    2. Multilingual intent parsing (English, Hindi, Hinglish, Bengali).
    3. Order Tracking intent ("where is my order", "status of order").
    4. Pharmacy medicine stock discovery ("pharmacies with Paracetamol in stock").
    5. Diagnostic Lab test booking assistance.
    6. Medical Specialty & verified Siliguri Doctor matching.
    7. Strict medical disclaimer and non-prescriptive navigation.
    """
    payload = request.get_json() or {}
    user_msg = payload.get("message", "").strip()
    lang = payload.get("language", "en")
    user_lat = payload.get("user_lat")
    user_lng = payload.get("user_lng")
    locality = payload.get("locality", "Siliguri")
    user_id = session.get("user_id")

    try:
        user_lat = float(user_lat) if user_lat is not None and user_lat != "" else None
        user_lng = float(user_lng) if user_lng is not None and user_lng != "" else None
    except (ValueError, TypeError):
        user_lat, user_lng = None, None

    if not user_msg:
        return jsonify({
            "intent": "GENERAL_TRIAGE",
            "reply_text": "Please describe your symptoms or what healthcare service you are looking for in Siliguri.",
            "recommended_specialty": "General Physician",
            "is_emergency": False,
            "doctor": None,
            "medicines": [],
            "lab_tests": [],
            "disclaimer": "MediNear AI does not provide medical diagnoses."
        })

    result = process_unified_healthcare_query(
        user_msg=user_msg,
        lang=lang,
        user_id=user_id,
        user_lat=user_lat,
        user_lng=user_lng,
        locality=locality
    )
    if isinstance(result, dict):
        result["success"] = True
    return jsonify(result)

# -----------------------------------------------------------------------------

# =============================================================================
# MY HEALTH HUB: MODULE 1-5 ADVANCED HEALTHCARE ECOSYSTEM ROUTES
# =============================================================================

@app.route("/health-hub")
@login_required
def health_hub_view():
    """
    Central Portal for My Health Hub:
    1. My Health AI Companion
    2. Medical Reports Analyzer
    3. Family Health Management
    4. Smart Medicine Reminder
    5. Video Consultation
    6. Health History
    """
    user_id = session["user_id"]
    current_user = db.session.get(User, user_id)

    health_profile = PatientHealthProfile.query.filter_by(user_id=user_id).first()
    family_members = FamilyMember.query.filter_by(primary_user_id=user_id).all()
    reports = MedicalReport.query.filter_by(user_id=user_id).order_by(MedicalReport.created_at.desc()).all()
    today_doses = sync_daily_doses_for_user(user_id)
    active_schedules = MedicineSchedule.query.filter_by(user_id=user_id, is_active=True).all()

    consultations = ConsultationSession.query.filter(
        (ConsultationSession.patient_user_id == user_id) |
        (ConsultationSession.doctor_id == current_user.doctor_id)
    ).order_by(ConsultationSession.created_at.desc()).all()

    doctors = Doctor.query.filter_by(verification_status=True).all()
    active_tab = request.args.get("tab", "companion")

    return render_template(
        "health_hub.html",
        active_page="health_hub",
        health_profile=health_profile,
        family_members=family_members,
        reports=reports,
        today_doses=today_doses,
        active_schedules=active_schedules,
        consultations=consultations,
        doctors=doctors,
        active_tab=active_tab,
        today_date=date.today()
    )

# -----------------------------------------------------------------------------
# Module 1 APIs: AI Personal Health Companion
# -----------------------------------------------------------------------------
@app.route("/api/health-companion/chat", methods=["POST"])
@login_required
def api_health_companion_chat():
    """AI Personal Health Companion conversation endpoint."""
    user_id = session["user_id"]
    data = request.get_json() or {}
    message = data.get("message", "").strip()
    language = data.get("language", "en")
    session_id = data.get("session_id", "default")
    fam_id = data.get("family_member_id")

    try:
        fam_id = int(fam_id) if fam_id else None
    except (ValueError, TypeError):
        fam_id = None

    res = process_companion_chat(
        user_id=user_id,
        message=message,
        language=language,
        session_id=session_id,
        family_member_id=fam_id,
        locality=session.get("locality", "Siliguri")
    )
    return jsonify(res)

@app.route("/api/health-companion/profile", methods=["GET"])
@login_required
def api_get_health_profile():
    """Fetches patient health profile."""
    user_id = session["user_id"]
    profile = PatientHealthProfile.query.filter_by(user_id=user_id).first()
    return jsonify({
        "success": True,
        "profile": profile.to_dict() if profile else None
    })

@app.route("/api/health-companion/profile/update", methods=["POST"])
@login_required
def api_update_health_profile():
    """Updates patient health profile with allergies, chronic illnesses, and vitals."""
    user_id = session["user_id"]
    data = request.get_json() or {}

    profile = PatientHealthProfile.query.filter_by(user_id=user_id).first()
    if not profile:
        profile = PatientHealthProfile(user_id=user_id)
        db.session.add(profile)

    if data.get("date_of_birth"):
        try:
            profile.date_of_birth = datetime.strptime(data["date_of_birth"], "%Y-%m-%d").date()
        except ValueError:
            pass

    if "gender" in data:
        profile.gender = data["gender"]
    if "blood_group" in data:
        profile.blood_group = data["blood_group"]
    if "height_cm" in data:
        profile.height_cm = float(data["height_cm"]) if data["height_cm"] is not None else None
    if "weight_kg" in data:
        profile.weight_kg = float(data["weight_kg"]) if data["weight_kg"] is not None else None
    if "allergies" in data:
        profile.allergies_list = data["allergies"]
    if "chronic_conditions" in data:
        profile.chronic_conditions_list = data["chronic_conditions"]
    if "current_medications" in data:
        profile.current_medications = data["current_medications"]
    if "past_surgeries" in data:
        profile.past_surgeries = data["past_surgeries"]
    if "family_medical_history" in data:
        profile.family_medical_history = data["family_medical_history"]
    if "emergency_contact_name" in data:
        profile.emergency_contact_name = data["emergency_contact_name"]
    if "emergency_contact_phone" in data:
        profile.emergency_contact_phone = data["emergency_contact_phone"]
    if "emergency_contact_relation" in data:
        profile.emergency_contact_relation = data["emergency_contact_relation"]

    log_audit_event(
        action="HEALTH_PROFILE_UPDATED",
        target_type="PatientHealthProfile",
        target_id=str(profile.id or user_id),
        details=f"Updated health profile for user {user_id}",
        user_id=user_id,
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": "Health profile updated successfully.",
        "profile": profile.to_dict()
    })

# -----------------------------------------------------------------------------
# Module 2 APIs: AI Medical Report Analyzer
# -----------------------------------------------------------------------------
@app.route("/api/reports/upload", methods=["POST"])
@login_required
def api_upload_medical_report():
    """Uploads, extracts, structures, and analyzes a PDF or image medical report."""
    user_id = session["user_id"]
    file_storage = request.files.get("report_file")
    report_title = request.form.get("report_title", "Medical Report")
    report_type = request.form.get("report_type", "Blood Test")
    report_date = request.form.get("report_date")
    laboratory_name = request.form.get("laboratory_name", "Diagnostic Laboratory")
    fam_id = request.form.get("family_member_id")

    try:
        fam_id = int(fam_id) if fam_id else None
    except (ValueError, TypeError):
        fam_id = None

    response_data, status_code = process_report_upload(
        user_id=user_id,
        file_storage=file_storage,
        report_title=report_title,
        report_type=report_type,
        report_date_str=report_date,
        laboratory_name=laboratory_name,
        family_member_id=fam_id
    )

    if response_data.get("success"):
        log_audit_event(
            action="MEDICAL_REPORT_UPLOADED",
            target_type="MedicalReport",
            target_id=str(response_data.get("report", {}).get("id")),
            details=f"Uploaded report '{report_title}'",
            user_id=user_id,
            ip_address=request.remote_addr
        )

    return jsonify(response_data), status_code

@app.route("/api/reports/<int:report_id>", methods=["GET"])
@login_required
def api_get_medical_report(report_id):
    """Retrieves structured diagnostic parameters and AI summary for a report."""
    user_id = session["user_id"]
    report = db.session.get(MedicalReport, report_id)
    if not report:
        return jsonify({"success": False, "message": "Report not found."}), 404

    # Authorization check
    if report.user_id != user_id and session.get("user_role") != "admin":
        return jsonify({"success": False, "message": "Unauthorized access to report."}), 403

    return jsonify({
        "success": True,
        "report": report.to_dict()
    })

@app.route("/api/reports/<int:report_id>/reanalyze", methods=["POST"])
@login_required
def api_reanalyze_medical_report(report_id):
    """Re-extracts text and re-parses clinical biomarkers for an existing report."""
    resp, code = reanalyze_report_by_id(
        report_id=report_id,
        user_id=session["user_id"],
        is_admin=(session.get("user_role") == "admin")
    )
    return jsonify(resp), code

@app.route("/api/reports/<int:report_id>", methods=["DELETE"])
@login_required
def api_delete_medical_report(report_id):
    """Deletes an uploaded medical report and its stored file."""
    resp, code = delete_report_by_id(
        report_id=report_id,
        user_id=session["user_id"],
        is_admin=(session.get("user_role") == "admin")
    )
    return jsonify(resp), code

@app.route("/reports/file/<int:report_id>")
@login_required
def view_report_file(report_id):
    """Secured private file view for uploaded medical reports."""
    user_id = session["user_id"]
    report = db.session.get(MedicalReport, report_id)
    if not report:
        abort(404)

    # Ownership / authorized provider check
    if not can_access_medical_report(report, user_id, session.get("user_role")):
        abort(403)

    safe_path = resolve_safe_instance_path(app.config["MEDICAL_REPORTS_FOLDER"], report.file_path)
    if not safe_path or not os.path.exists(safe_path):
        abort(404)

    return send_file(safe_path, download_name=secure_filename(report.file_name or "medical_report"), as_attachment=True)

@app.route("/api/reports/compare", methods=["GET", "POST"])
@login_required
def api_compare_reports():
    """Unified report comparison API. Supports comparing two reports or querying historical biomarker trends."""
    user_id = session.get("user_id")
    
    # Check if comparing two reports
    report_ids_param = request.args.get("report_ids")
    rep1 = None
    rep2 = None
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        rep1 = data.get("report_id_1")
        rep2 = data.get("report_id_2")
        if not rep1 and data.get("report_ids"):
            r_ids = data.get("report_ids")
            if isinstance(r_ids, list) and len(r_ids) >= 2:
                rep1, rep2 = r_ids[0], r_ids[1]
            elif isinstance(r_ids, list) and len(r_ids) == 1:
                rep1 = rep2 = r_ids[0]
    elif report_ids_param:
        parts = [p.strip() for p in report_ids_param.split(",") if p.strip()]
        if len(parts) >= 2:
            rep1, rep2 = parts[0], parts[1]
        elif len(parts) == 1:
            rep1 = rep2 = parts[0]

    if rep1 and rep2:
        try:
            from services.timeline_service import compare_medical_reports
            result, status = compare_medical_reports(user_id=user_id, report_id_1=int(rep1), report_id_2=int(rep2))
            return jsonify(result), status
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 400

    # Otherwise return historical time-series trends
    test_name = request.args.get("test_name", "Hemoglobin")
    fam_id = request.args.get("family_member_id")
    try:
        fam_id = int(fam_id) if fam_id else None
    except (ValueError, TypeError):
        fam_id = None

    trends = get_historical_biomarker_trends(user_id=user_id, test_name=test_name, family_member_id=fam_id)
    return jsonify({
        "success": True,
        "test_name": test_name,
        "trends": trends
    })

# -----------------------------------------------------------------------------
# Module 3 APIs: Family Health Management
# -----------------------------------------------------------------------------
@app.route("/api/family/members", methods=["GET"])
@login_required
def api_list_family_members():
    """Lists authorized family member profiles for the primary account."""
    user_id = session["user_id"]
    members = FamilyMember.query.filter_by(primary_user_id=user_id).all()
    return jsonify({
        "success": True,
        "members": [m.to_dict() for m in members]
    })

@app.route("/api/family/members/add", methods=["POST"])
@login_required
def api_add_family_member():
    """Adds a new family member profile and assigns default access permissions."""
    user_id = session["user_id"]
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    relationship = data.get("relationship", "Other").strip()

    if not name:
        return jsonify({"success": False, "message": "Family member name is required."}), 400

    dob = None
    if data.get("date_of_birth"):
        try:
            dob = datetime.strptime(data["date_of_birth"], "%Y-%m-%d").date()
        except ValueError:
            pass

    fam = FamilyMember(
        primary_user_id=user_id,
        name=name,
        relationship=relationship,
        gender=data.get("gender", "Not Specified"),
        date_of_birth=dob,
        blood_group=data.get("blood_group", "Not Specified"),
        allergies_json=json.dumps(data.get("allergies", [])),
        chronic_conditions_json=json.dumps(data.get("chronic_conditions", [])),
        emergency_phone=data.get("emergency_phone"),
        notes=data.get("notes")
    )
    db.session.add(fam)
    db.session.commit()

    # Assign default consent permission
    perm = FamilyAccessPermission(
        family_member_id=fam.id,
        granted_by_user_id=user_id,
        can_view_records=True,
        can_upload_reports=True,
        can_book_appointments=True,
        can_manage_medicines=True,
        consent_status="ACTIVE",
        consent_notes="Created by primary user."
    )
    db.session.add(perm)

    log_audit_event(
        action="FAMILY_MEMBER_ADDED",
        target_type="FamilyMember",
        target_id=str(fam.id),
        details=f"Added family member {name} ({relationship})",
        user_id=user_id,
        ip_address=request.remote_addr
    )

    db.session.commit()
    return jsonify({
        "success": True,
        "message": f"Family member '{name}' added successfully.",
        "member": fam.to_dict()
    }), 201

@app.route("/api/family/members/<int:member_id>/delete", methods=["POST"])
@login_required
def api_delete_family_member(member_id):
    """Deletes family member profile."""
    user_id = session["user_id"]
    fam = db.session.get(FamilyMember, member_id)
    if not fam or fam.primary_user_id != user_id:
        return jsonify({"success": False, "message": "Family member not found or unauthorized."}), 404

    fam_name = fam.name
    db.session.delete(fam)
    db.session.commit()

    log_audit_event(
        action="FAMILY_MEMBER_DELETED",
        target_type="FamilyMember",
        target_id=str(member_id),
        details=f"Deleted family member {fam_name}",
        user_id=user_id,
        ip_address=request.remote_addr
    )

    return jsonify({
        "success": True,
        "message": f"Family member '{fam_name}' removed."
    })

@app.route("/api/family/members/<int:member_id>/permissions", methods=["POST"])
@login_required
def api_update_family_permissions(member_id):
    """Updates access permissions and consent for family member records."""
    user_id = session["user_id"]
    fam = db.session.get(FamilyMember, member_id)
    if not fam or fam.primary_user_id != user_id:
        return jsonify({"success": False, "message": "Unauthorized."}), 403

    perm = FamilyAccessPermission.query.filter_by(family_member_id=member_id).first()
    if not perm:
        perm = FamilyAccessPermission(family_member_id=member_id, granted_by_user_id=user_id)
        db.session.add(perm)

    data = request.get_json() or {}
    if "can_view_records" in data:
        perm.can_view_records = bool(data["can_view_records"])
    if "can_upload_reports" in data:
        perm.can_upload_reports = bool(data["can_upload_reports"])
    if "can_book_appointments" in data:
        perm.can_book_appointments = bool(data["can_book_appointments"])
    if "can_manage_medicines" in data:
        perm.can_manage_medicines = bool(data["can_manage_medicines"])

    db.session.commit()
    return jsonify({
        "success": True,
        "message": "Permissions updated.",
        "permissions": perm.to_dict()
    })

# -----------------------------------------------------------------------------
# Module 4 APIs: Smart Medicine Reminder
# -----------------------------------------------------------------------------
@app.route("/api/reminders/today", methods=["GET"])
@login_required
def api_get_today_reminders():
    """Returns today's dose schedule for user and active family members."""
    user_id = session["user_id"]
    doses = sync_daily_doses_for_user(user_id)
    return jsonify({
        "success": True,
        "date": date.today().isoformat(),
        "doses": [d.to_dict() for d in doses]
    })

@app.route("/api/reminders/schedules", methods=["GET"])
@login_required
def api_get_medicine_schedules():
    """Lists all active and historical medication schedules."""
    user_id = session["user_id"]
    schedules = MedicineSchedule.query.filter_by(user_id=user_id).order_by(MedicineSchedule.created_at.desc()).all()
    return jsonify({
        "success": True,
        "schedules": [s.to_dict() for s in schedules]
    })

@app.route("/api/reminders/schedules/add", methods=["POST"])
@login_required
def api_add_medicine_schedule():
    """Creates a new medication schedule with morning, afternoon, night slots."""
    user_id = session["user_id"]
    data = request.get_json() or {}
    name = data.get("medicine_name", "").strip()
    if not name:
        return jsonify({"success": False, "message": "Medicine name is required."}), 400

    start_date = date.today()
    if data.get("start_date"):
        try:
            start_date = datetime.strptime(data["start_date"], "%Y-%m-%d").date()
        except ValueError:
            pass

    end_date = None
    if data.get("end_date"):
        try:
            end_date = datetime.strptime(data["end_date"], "%Y-%m-%d").date()
        except ValueError:
            pass

    fam_id = data.get("family_member_id")
    try:
        fam_id = int(fam_id) if fam_id else None
    except (ValueError, TypeError):
        fam_id = None

    total_qty = int(data.get("total_quantity", 30))
    refill_th = int(data.get("refill_threshold", 5))

    sched = MedicineSchedule(
        user_id=user_id,
        family_member_id=fam_id,
        medicine_name=name,
        dosage=data.get("dosage", "1 Tablet"),
        instructions=data.get("instructions", "Take after meals"),
        start_date=start_date,
        end_date=end_date,
        schedule_morning=bool(data.get("schedule_morning", True)),
        morning_time=data.get("morning_time", "08:00"),
        schedule_afternoon=bool(data.get("schedule_afternoon", False)),
        afternoon_time=data.get("afternoon_time", "13:00"),
        schedule_night=bool(data.get("schedule_night", True)),
        night_time=data.get("night_time", "20:30"),
        total_quantity=total_qty,
        remaining_quantity=total_qty,
        refill_threshold=refill_th,
        is_active=True
    )
    db.session.add(sched)
    db.session.commit()

    # Generate daily doses immediately
    sync_daily_doses_for_user(user_id)

    return jsonify({
        "success": True,
        "message": f"Medication schedule for '{name}' created.",
        "schedule": sched.to_dict()
    }), 201

@app.route("/api/reminders/doses/<int:dose_id>/status", methods=["POST"])
@login_required
def api_update_dose_status(dose_id):
    """Marks a daily dose as TAKEN or SKIPPED and logs pill adherence."""
    user_id = session["user_id"]
    data = request.get_json() or {}
    action = data.get("action", "TAKEN")
    notes = data.get("notes")

    res, status_code = record_dose_action(dose_id=dose_id, user_id=user_id, action=action, notes=notes)
    return jsonify(res), status_code

# -----------------------------------------------------------------------------
# Module 5 APIs: Video Consultation
# -----------------------------------------------------------------------------
@app.route("/api/video/consultations/book", methods=["POST"])
@login_required
def api_book_video_consultation():
    """Books an online video consultation and creates a unique consultation room."""
    user_id = session["user_id"]
    data = request.get_json() or {}
    doctor_id = data.get("doctor_id")
    appointment_date = data.get("appointment_date")
    time_slot = data.get("time_slot", "06:00 PM")
    symptoms = data.get("symptoms", "Online teleconsultation")
    fam_id = data.get("family_member_id")

    if not doctor_id or not appointment_date:
        return jsonify({"success": False, "message": "Doctor and appointment date required."}), 400

    doctor = db.session.get(Doctor, int(doctor_id))
    if not doctor:
        return jsonify({"success": False, "message": "Doctor not found."}), 404

    user = db.session.get(User, user_id)
    patient_name = user.name
    if fam_id:
        fam = db.session.get(FamilyMember, int(fam_id))
        if fam and fam.primary_user_id == user_id:
            patient_name = f"{fam.name} ({fam.relationship})"

    # Prevent double booking same doctor video slot
    existing_slot = Appointment.query.filter_by(
        doctor_id=doctor.id, appointment_date=str(appointment_date), time_slot=str(time_slot)
    ).first()
    if existing_slot and existing_slot.status != "Cancelled":
        return jsonify({
            "success": False,
            "error": "SLOT_UNAVAILABLE",
            "message": f"Selected slot ({time_slot} on {appointment_date}) is already booked."
        }), 409

    # Create Appointment
    booking_ref = f"APT-VID-{uuid.uuid4().hex[:6].upper()}"
    new_apt = Appointment(
        booking_ref=booking_ref,
        user_id=user_id,
        doctor_id=doctor.id,
        patient_name=patient_name,
        patient_phone=user.phone,
        patient_email=user.email,
        appointment_date=str(appointment_date),
        time_slot=str(time_slot),
        mode="Online Video Consultation",
        symptoms=symptoms,
        fee=f"₹{doctor.consultation_fee or 500}",
        status="Confirmed",
        family_member_id=int(fam_id) if fam_id else None
    )
    db.session.add(new_apt)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": "SLOT_UNAVAILABLE",
            "message": f"Selected slot ({time_slot} on {appointment_date}) is already booked."
        }), 409

    # Create Consultation Session
    cons_session = create_consultation_session(
        doctor_id=doctor.id,
        patient_user_id=user_id,
        appointment_id=new_apt.id,
        family_member_id=int(fam_id) if fam_id else None,
        title=f"Online Consultation with {doctor.name} ({doctor.specialty})"
    )

    log_audit_event(
        action="VIDEO_CONSULTATION_BOOKED",
        target_type="ConsultationSession",
        target_id=cons_session.room_id,
        details=f"Booked session with {doctor.name} for {patient_name}",
        user_id=user_id,
        ip_address=request.remote_addr
    )

    return jsonify({
        "success": True,
        "message": "Video consultation booked successfully.",
        "booking_ref": booking_ref,
        "session": cons_session.to_dict()
    }), 201

@app.route("/video/room/<room_id>")
@login_required
def video_room_view(room_id):
    """Protected real WebRTC video call room."""
    user_id = session["user_id"]
    is_auth, role, cons_session = verify_room_access(room_id, user_id)
    if not is_auth or not cons_session:
        flash("You are not authorized to join this consultation room.", "danger")
        return redirect(url_for("health_hub_view", tab="consultations"))

    return render_template(
        "video_room.html",
        room_id=room_id,
        user_role=role,
        session_record=cons_session,
        ice_servers=DEFAULT_ICE_SERVERS,
        active_page="health_hub"
    )

@app.route("/api/video/room/<room_id>/complete", methods=["POST"])
@login_required
def api_complete_video_consultation(room_id):
    """Doctor endpoint to complete teleconsultation and issue digital prescription."""
    user_id = session["user_id"]
    data = request.get_json() or {}
    notes = data.get("notes")
    prescription_text = data.get("prescription_text")

    res, status_code = end_consultation_session(
        room_id=room_id,
        user_id=user_id,
        notes=notes,
        prescription_text=prescription_text
    )
    return jsonify(res), status_code

@app.route("/api/video/room/<room_id>/signal", methods=["POST"])
@login_required
def api_video_signal_push(room_id):
    """HTTP fallback signaling endpoint: client pushes SDP offer/answer/candidate."""
    user_id = session["user_id"]
    is_auth, _, _ = verify_room_access(room_id, user_id)
    if not is_auth:
        return jsonify({"success": False, "message": "Unauthorized"}), 403

    data = request.get_json() or {}
    payload = data.get("payload", {})
    push_http_signal(room_id, user_id, payload)
    return jsonify({"success": True})

@app.route("/api/video/room/<room_id>/signals", methods=["GET"])
@login_required
def api_video_signal_poll(room_id):
    """HTTP fallback signaling endpoint: client polls signals since timestamp."""
    user_id = session["user_id"]
    is_auth, _, _ = verify_room_access(room_id, user_id)
    if not is_auth:
        return jsonify({"success": False, "message": "Unauthorized"}), 403

    since_ts = float(request.args.get("since", 0.0))
    signals = poll_http_signals(room_id, user_id, since_ts)
    return jsonify({"success": True, "signals": signals})

# -----------------------------------------------------------------------------
# Module 6 APIs: Health History Timeline
# -----------------------------------------------------------------------------
@app.route("/api/health-history", methods=["GET"])
@login_required
def api_get_health_history():
    """Aggregates unified chronological timeline of all patient health events."""
    user_id = session["user_id"]
    events = []

    # 1. Doctor Appointments
    apts = Appointment.query.filter_by(user_id=user_id).all()
    for a in apts:
        events.append({
            "type": "appointment",
            "category": "Clinic Visit",
            "title": f"Consultation with {a.doctor_name}",
            "date": a.appointment_date,
            "description": f"Specialty: {a.specialty} &bull; Mode: {a.mode} &bull; Status: {a.status}",
            "created_at": a.created_at
        })

    # 2. Medical Reports
    reports = MedicalReport.query.filter_by(user_id=user_id).all()
    for r in reports:
        events.append({
            "type": "report",
            "category": "Diagnostic Report",
            "title": f"Lab Report: {r.report_title}",
            "date": r.report_date.isoformat() if r.report_date else r.created_at.strftime('%Y-%m-%d'),
            "description": f"Analyzed {r.total_tests_count} parameters &bull; {r.abnormal_count} out-of-range findings.",
            "created_at": r.created_at
        })

    # 3. Telehealth Sessions
    sessions = ConsultationSession.query.filter_by(patient_user_id=user_id).all()
    for s in sessions:
        events.append({
            "type": "consultation",
            "category": "Video Consultation",
            "title": s.title,
            "date": s.scheduled_time.strftime('%Y-%m-%d') if s.scheduled_time else s.created_at.strftime('%Y-%m-%d'),
            "description": f"Telehealth visit with {s.doctor.name if s.doctor else 'Doctor'} &bull; Status: {s.status}",
            "created_at": s.created_at
        })

    # 4. Prescriptions
    prescriptions = Prescription.query.filter_by(user_id=user_id).all()
    for p in prescriptions:
        events.append({
            "type": "prescription",
            "category": "Prescription",
            "title": f"Prescription #{p.prescription_code}",
            "date": p.uploaded_at.strftime('%Y-%m-%d') if p.uploaded_at else "2026-10-15",
            "description": f"Issued by {p.doctor_name or 'Physician'} &bull; Status: {p.status}",
            "created_at": p.uploaded_at
        })

    # Sort reverse chronological by created_at
    events.sort(key=lambda x: x["created_at"] or datetime.min, reverse=True)

    return jsonify({
        "success": True,
        "events": events
    })



# =============================================================================
# MediNear AI 2.0: Tech Fest Upgrade Routes & APIs
# =============================================================================

# -----------------------------------------------------------------------------
# 1. AI Prescription Scanner Routes
# -----------------------------------------------------------------------------
@app.route("/prescription-scanner", endpoint="prescription_scanner")
@app.route("/prescription-scanner", endpoint="prescription_scanner_view")
@login_required
def prescription_scanner():
    """AI Prescription Scanner Page: OCR extraction and structured reminder sync."""
    user_id = session.get("user_id")
    family_members = FamilyMember.query.filter_by(primary_user_id=user_id).all()
    recent_scans = ScannedPrescription.query.filter_by(user_id=user_id).order_by(ScannedPrescription.created_at.desc()).limit(10).all()
    return render_template(
        "prescription_scanner.html",
        active_page="prescription_scanner",
        family_members=family_members,
        recent_scans=recent_scans,
        prescriptions=recent_scans
    )


@app.route("/api/prescriptions/scan", methods=["POST"])
@login_required
def api_scan_prescription():
    """Uploads and runs OCR extraction on a medical prescription."""
    user_id = session.get("user_id")
    file_obj = request.files.get("prescription_file") or request.files.get("file")
    if not file_obj or not file_obj.filename:
        return jsonify({"success": False, "message": "No file uploaded."}), 400
    family_member_id = request.form.get("family_member_id")
    notes = request.form.get("notes")

    try:
        family_member_id = int(family_member_id) if family_member_id else None
    except ValueError:
        family_member_id = None

    result, status = process_prescription_upload(
        user_id=user_id,
        file_storage=file_obj,
        family_member_id=family_member_id,
        notes=notes
    )
    if isinstance(result, dict) and "prescription" in result and "id" in result["prescription"]:
        result["prescription_id"] = result["prescription"]["id"]
    return jsonify(result), status


@app.route("/api/prescriptions/<int:scan_id>/confirm-sync", methods=["POST"])
@login_required
def api_confirm_and_sync_prescription(scan_id):
    """Syncs confirmed scanned medicines to the smart medicine reminder module."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or {}
    confirmed_meds = data.get("medicines") or data.get("items") or []

    result, status = sync_prescription_to_reminders(
        user_id=user_id,
        scanned_prescription_id=scan_id,
        confirmed_medicines=confirmed_meds
    )
    return jsonify(result), status


@app.route("/api/prescriptions/<int:scan_id>", methods=["GET"])
@login_required
def api_get_scanned_prescription(scan_id):
    """Retrieves details of a scanned prescription."""
    user_id = session.get("user_id")
    rx = ScannedPrescription.query.filter_by(id=scan_id, user_id=user_id).first()
    if not rx:
        return jsonify({"success": False, "message": "Prescription not found."}), 404
    return jsonify({"success": True, "prescription": rx.to_dict()})


# -----------------------------------------------------------------------------
# 2. Smart Health Timeline & AI Report Comparison Routes
# -----------------------------------------------------------------------------
@app.route("/health-timeline", endpoint="health_timeline")
@app.route("/health-timeline", endpoint="health_timeline_view")
@login_required
def health_timeline():
    """Interactive Smart Health Timeline and Longitudinal AI Report Comparator."""
    user_id = session.get("user_id")
    family_members = FamilyMember.query.filter_by(primary_user_id=user_id).all()
    reports = MedicalReport.query.filter_by(user_id=user_id).order_by(MedicalReport.created_at.desc()).all()
    latest_measurements = HealthMeasurement.query.filter_by(user_id=user_id).order_by(HealthMeasurement.recorded_at.desc()).limit(6).all()
    timeline_data = get_patient_health_timeline(user_id=user_id)
    return render_template(
        "health_timeline.html",
        active_page="health_timeline",
        family_members=family_members,
        reports=reports,
        latest_measurements=latest_measurements,
        vitals=latest_measurements,
        timeline=timeline_data
    )


@app.route("/api/health-timeline", methods=["GET"])
@login_required
def api_get_health_timeline():
    """Returns aggregated chronological health timeline events."""
    user_id = session.get("user_id")
    filter_range = request.args.get("range", "all")
    category = request.args.get("category", "all")
    family_member_id = request.args.get("family_member_id")

    try:
        family_member_id = int(family_member_id) if family_member_id else None
    except ValueError:
        family_member_id = None

    data = get_patient_health_timeline(
        user_id=user_id,
        family_member_id=family_member_id,
        filter_range=filter_range,
        category=category
    )
    return jsonify(data)


@app.route("/api/health-vitals/log", methods=["POST"])
@login_required
def api_log_health_vital():
    """Logs numeric vital signs (Blood Pressure, Sugar, SpO2, Temp, etc.). Supports batch and single entry."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or request.form.to_dict()
    notes = data.get("notes")
    family_member_id = data.get("family_member_id")

    try:
        family_member_id = int(family_member_id) if family_member_id else None
    except (ValueError, TypeError):
        family_member_id = None

    # Check for multi-field vitals submission (e.g. from modal)
    vital_mappings = [
        ("systolic_bp", "Blood Pressure Systolic", "mmHg"),
        ("diastolic_bp", "Blood Pressure Diastolic", "mmHg"),
        ("blood_sugar", "Blood Glucose", "mg/dL"),
        ("heart_rate", "Heart Rate", "bpm"),
        ("oxygen_saturation", "Oxygen Saturation", "%"),
        ("temperature", "Body Temperature", "°F"),
        ("weight_kg", "Body Weight", "kg")
    ]

    logged_count = 0
    for key, name, unit in vital_mappings:
        if key in data and data[key] is not None and str(data[key]).strip() != "":
            try:
                v = float(data[key])
                log_health_vital(
                    user_id=user_id,
                    parameter_name=name,
                    value=v,
                    unit=unit,
                    notes=notes,
                    family_member_id=family_member_id
                )
                logged_count += 1
            except (ValueError, TypeError):
                pass

    if logged_count > 0:
        return jsonify({
            "success": True,
            "message": f"Successfully recorded {logged_count} vital parameter(s).",
            "count": logged_count
        }), 201

    # Single parameter fallback
    param_name = data.get("parameter_name")
    val_raw = data.get("value")
    unit = data.get("unit")

    try:
        value = float(val_raw)
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "A valid numeric vital value is required."}), 400

    result, status = log_health_vital(
        user_id=user_id,
        parameter_name=param_name,
        value=value,
        unit=unit,
        notes=notes,
        family_member_id=family_member_id
    )
    return jsonify(result), status





# -----------------------------------------------------------------------------
# 3. Emergency SOS & Medical Card Routes
# -----------------------------------------------------------------------------
@app.route("/api/emergency-sos/trigger", methods=["POST"])
@login_required
def api_trigger_sos():
    """Triggers an Emergency SOS alert, locates nearest trauma hospitals, and snapshots medical card."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or {}

    lat = data.get("latitude")
    lng = data.get("longitude")
    locality = data.get("locality")
    emergency_type = data.get("emergency_type", "Acute Medical Emergency")

    try:
        lat = float(lat) if lat is not None else None
        lng = float(lng) if lng is not None else None
    except (TypeError, ValueError):
        lat, lng = None, None

    result, status = trigger_emergency_sos(
        user_id=user_id,
        lat=lat,
        lng=lng,
        locality=locality,
        emergency_type=emergency_type
    )
    if isinstance(result, dict):
        result["hospitals"] = result.get("nearest_hospitals", [])
        result["medical_id"] = result.get("emergency_card", {})
    return jsonify(result), status


@app.route("/api/emergency-sos/medical-card", methods=["GET"])
@login_required
def api_get_emergency_card():
    """Returns the patient's Emergency Medical ID Card."""
    user_id = session.get("user_id")
    card_data = get_emergency_medical_card(user_id)
    inner_card = card_data.get("emergency_card", card_data)
    return jsonify({
        "success": True,
        "card": inner_card,
        "emergency_card": inner_card,
        **inner_card
    })


@app.route("/api/emergency-contacts", methods=["GET", "POST"])
@login_required
def api_emergency_contacts():
    """List or add saved emergency contacts for the authenticated user."""
    user_id = session.get("user_id")
    if request.method == "GET":
        return jsonify({"success": True, "contacts": list_emergency_contacts(user_id)})

    data = request.get_json(silent=True) or {}
    res, status = add_emergency_contact(
        user_id=user_id,
        name=data.get("name", ""),
        phone=data.get("phone", ""),
        relationship=data.get("relationship", "Family"),
        is_primary=bool(data.get("is_primary", False))
    )
    return jsonify(res), status


@app.route("/api/emergency-contacts/<int:contact_id>", methods=["PUT", "POST", "DELETE"])
@login_required
def api_emergency_contact_detail(contact_id):
    """Edit or remove a saved emergency contact owned by the authenticated user."""
    user_id = session.get("user_id")
    if request.method == "DELETE":
        res, status = delete_emergency_contact(user_id, contact_id)
        return jsonify(res), status

    data = request.get_json(silent=True) or {}
    res, status = update_emergency_contact(
        user_id=user_id,
        contact_id=contact_id,
        name=data.get("name"),
        phone=data.get("phone"),
        relationship=data.get("relationship"),
        is_primary=data.get("is_primary")
    )
    return jsonify(res), status


# -----------------------------------------------------------------------------
# 4. Preventive Health & Wellness Dashboard Routes
# -----------------------------------------------------------------------------
@app.route("/wellness", endpoint="wellness")
@app.route("/wellness", endpoint="wellness_view")
@app.route("/wellness", endpoint="wellness_dashboard")
@login_required
def wellness_dashboard():
    """Preventive Health & Daily Wellness Dashboard."""
    user_id = session.get("user_id")
    today_log = get_or_create_today_wellness(user_id)
    screenings = get_user_preventive_screenings(user_id)
    score = today_log.calculate_wellness_score()
    return render_template(
        "wellness_dashboard.html",
        active_page="wellness",
        wellness=today_log.to_dict(),
        today_log=today_log,
        score=score,
        screenings=screenings
    )


@app.route("/api/wellness/today", methods=["GET"])
@login_required
def api_get_wellness_today():
    """Returns today's wellness habits and score breakdown."""
    user_id = session.get("user_id")
    log = get_or_create_today_wellness(user_id)
    return jsonify({"success": True, "wellness": log.to_dict()})


@app.route("/api/wellness/update", methods=["POST"])
@login_required
def api_update_wellness():
    """Updates today's hydration, sleep, exercise, steps, or mood."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or {}

    water_delta = data.get("water_delta_ml")
    if water_delta is None and "water_ml" in data:
        current_log = get_or_create_today_wellness(user_id)
        water_delta = int(data.get("water_ml")) - current_log.water_intake_ml

    sleep = data.get("sleep_hours")
    activity = data.get("activity_minutes")
    steps = data.get("steps") if data.get("steps") is not None else data.get("steps_count")
    mood = data.get("mood")
    notes = data.get("notes")

    result, status = update_wellness_log(
        user_id=user_id,
        water_delta_ml=int(water_delta) if water_delta is not None else None,
        sleep_hours=float(sleep) if sleep is not None else None,
        activity_minutes=int(activity) if activity is not None else None,
        steps=int(steps) if steps is not None else None,
        mood=mood,
        notes=notes
    )
    if isinstance(result, dict):
        score_val = result.get("wellness_score") or (result.get("log") or {}).get("wellness_score", 75)
        cat = "Excellent" if score_val >= 80 else "Good" if score_val >= 60 else "Needs Attention"
        cat_class = "success" if score_val >= 80 else "primary" if score_val >= 60 else "warning"
        result["score"] = {
            "overall_score": score_val,
            "category": cat,
            "category_class": cat_class,
            "dynamic_tip": (
                "Outstanding habits! You are meeting optimal hydration, sleep, and activity benchmarks."
                if score_val >= 80 else
                "Great progress! Try to increase your water intake and complete 30+ minutes of brisk walking."
            )
        }
    return jsonify(result), status


@app.route("/api/wellness/screenings", methods=["GET"])
@login_required
def api_get_screenings():
    """Returns the patient's preventive health screenings."""
    user_id = session.get("user_id")
    screenings = get_user_preventive_screenings(user_id)
    return jsonify({"success": True, "screenings": screenings})


@app.route("/api/wellness/screenings/<int:screening_id>/complete", methods=["POST"])
@login_required
def api_complete_screening(screening_id):
    """Marks a preventive screening completed and schedules next due date."""
    user_id = session.get("user_id")
    result, status = mark_screening_completed(user_id, screening_id)
    return jsonify(result), status


# -----------------------------------------------------------------------------
# 5. Smart Doctor Matching Route Upgrade
# -----------------------------------------------------------------------------
@app.route("/api/doctors/smart-match", methods=["GET", "POST"])
def api_smart_doctor_match():
    """Intelligently matches and ranks doctors with explainable recommendation badges."""
    data = request.get_json(silent=True) or request.args.to_dict()
    query_text = data.get("query") or data.get("q")
    specialty = data.get("specialty")
    locality = data.get("locality")
    max_fee = data.get("max_fee")
    language = data.get("language")
    user_lat = data.get("lat")
    user_lng = data.get("lng")

    try:
        max_fee = int(max_fee) if max_fee else None
    except ValueError:
        max_fee = None

    try:
        user_lat = float(user_lat) if user_lat else None
        user_lng = float(user_lng) if user_lng else None
    except ValueError:
        user_lat, user_lng = None, None

    ranked_doctors = match_doctors_smart(
        query_text=query_text,
        specialty_filter=specialty,
        locality_filter=locality,
        max_fee=max_fee,
        preferred_language=language,
        user_lat=user_lat,
        user_lng=user_lng,
        limit=20
    )
    return jsonify({
        "success": True,
        "count": len(ranked_doctors),
        "location_provided": user_lat is not None and user_lng is not None,
        "doctors": ranked_doctors
    })


# -----------------------------------------------------------------------------
# 5.1 Route & Navigation API (P0-F2)
# -----------------------------------------------------------------------------
def _is_valid_lat(val) -> bool:
    """Return True if val is a valid latitude (-90 to 90)."""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return -90.0 <= f <= 90.0


def _is_valid_lng(val) -> bool:
    """Return True if val is a valid longitude (-180 to 180)."""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return -180.0 <= f <= 180.0


def _fetch_osrm_route(origin_lat: float, origin_lng: float,
                      dest_lat: float, dest_lng: float,
                      timeout: int = 10) -> dict | None:
    """
    Call the public OSRM demo service for driving route geometry, distance, duration.

    Returns dict with keys: route_geometry (GeoJSON LineString), distance_m,
    duration_s, route_source ("osrm"). Returns None on any failure so the
    caller can fall back to straight-line distance.
    """
    import urllib.request
    base_url = app.config.get(
        "OSRM_BASE_URL", "https://router.project-osrm.org"
    ).rstrip("/")
    url = (
        f"{base_url}/route/v1/driving/"
        f"{origin_lng},{origin_lat};{dest_lng},{dest_lat}"
        f"?overview=full&geometries=geojson&steps=false"
    )
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "MediNearAI-RouteService/1.0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("code") != "Ok" or not data.get("routes"):
            return None
        route = data["routes"][0]
        geometry = route.get("geometry")
        return {
            "route_geometry": geometry,
            "distance_m": route.get("distance"),
            "duration_s": route.get("duration"),
            "route_source": "osrm",
        }
    except Exception:
        return None


@app.route("/api/route", methods=["GET", "POST"])
def api_route():
    """
    Returns route geometry, distance, duration, and a Google Maps deep link
    from the user's GPS origin to a doctor/clinic destination.

    Query params or JSON body: origin_lat, origin_lng, dest_lat, dest_lng.
    """
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
    else:
        data = request.args.to_dict()

    origin_lat = data.get("origin_lat")
    origin_lng = data.get("origin_lng")
    dest_lat = data.get("dest_lat")
    dest_lng = data.get("dest_lng")

    # Validate presence
    for name, val in (("origin_lat", origin_lat), ("origin_lng", origin_lng),
                      ("dest_lat", dest_lat), ("dest_lng", dest_lng)):
        if val is None or val == "":
            return jsonify({
                "success": False,
                "error": "MISSING_COORDINATE",
                "message": f"{name} is required"
            }), 400

    # Validate types and ranges
    try:
        origin_lat = float(origin_lat)
        origin_lng = float(origin_lng)
        dest_lat = float(dest_lat)
        dest_lng = float(dest_lng)
    except (ValueError, TypeError):
        return jsonify({
            "success": False,
            "error": "INVALID_COORDINATE",
            "message": "All coordinates must be valid numbers"
        }), 400

    for name, val, validator in (("origin_lat", origin_lat, _is_valid_lat),
                                 ("origin_lng", origin_lng, _is_valid_lng),
                                 ("dest_lat", dest_lat, _is_valid_lat),
                                 ("dest_lng", dest_lng, _is_valid_lng)):
        if not validator(val):
            return jsonify({
                "success": False,
                "error": "INVALID_COORDINATE",
                "message": f"{name} out of valid range"
            }), 400

    # Try OSRM for actual driving route
    osrm_result = _fetch_osrm_route(origin_lat, origin_lng, dest_lat, dest_lng)

    if osrm_result:
        route_source = "osrm"
        distance_m = osrm_result["distance_m"]
        duration_s = osrm_result["duration_s"]
        route_geometry = osrm_result["route_geometry"]
    else:
        # Fallback: straight-line haversine distance, no geometry
        from models import calculate_haversine_distance
        dist_km = calculate_haversine_distance(
            origin_lat, origin_lng, dest_lat, dest_lng
        )
        if dist_km is None:
            return jsonify({
                "success": False,
                "error": "DISTANCE_CALCULATION_FAILED",
                "message": "Could not calculate distance between coordinates"
            }), 500
        distance_m = dist_km * 1000.0
        duration_s = None  # no driving duration without OSRM
        route_geometry = None
        route_source = "straight_line"

    # Google Maps directions deep link
    maps_url = (
        f"https://www.google.com/maps/dir/?api=1&origin="
        f"{origin_lat},{origin_lng}&destination={dest_lat},{dest_lng}"
        f"&travelmode=driving"
    )

    return jsonify({
        "success": True,
        "origin": {"lat": origin_lat, "lng": origin_lng},
        "destination": {"lat": dest_lat, "lng": dest_lng},
        "distance_m": round(distance_m, 1),
        "distance_km": round(distance_m / 1000.0, 2),
        "duration_s": duration_s,
        "duration_min": round(duration_s / 60.0, 1) if duration_s else None,
        "route_geometry": route_geometry,
        "route_source": route_source,
        "google_maps_url": maps_url,
        "note": (
            "Route computed via public OSRM demo service (development/demo). "
            "For production SLA, use a commercial routing provider."
        ) if route_source == "osrm" else (
            "OSRM unavailable; straight-line distance shown. No route geometry available."
        )
    })


# -----------------------------------------------------------------------------
# 6. Razorpay Test Payment Integration Endpoints
# -----------------------------------------------------------------------------
@app.route("/api/payment/create-order", methods=["POST"])
@limiter.limit("30 per minute")
@login_required
def api_payment_create_order():
    """Creates local PAYMENT_PENDING order and Razorpay Test Mode order with server-side totals."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or {}
    res, status = create_razorpay_checkout_order(user_id=user_id, data=data)
    return jsonify(res), status


@app.route("/api/payment/verify", methods=["POST"])
@limiter.limit("30 per minute")
@login_required
def api_payment_verify():
    """Verifies Razorpay signature, checks captured status/amount/INR currency, and confirms order."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or {}
    res, status = verify_razorpay_payment(user_id=user_id, data=data)
    return jsonify(res), status


@app.route("/api/payment/failure", methods=["POST"])
@limiter.limit("30 per minute")
@login_required
def api_payment_failure():
    """Handles cancelled or failed Razorpay checkout: preserves cart and releases reserved stock."""
    user_id = session.get("user_id")
    data = request.get_json(silent=True) or {}
    res, status = handle_razorpay_failure_or_cancel(user_id=user_id, data=data)
    return jsonify(res), status


@app.route("/api/payment/webhook", methods=["POST"])
@csrf.exempt
@limiter.limit("60 per minute")
def api_razorpay_webhook():
    """Official Razorpay Webhook endpoint with HMAC signature verification and idempotency."""
    raw_body = request.get_data(as_text=True) or ""
    signature = request.headers.get("X-Razorpay-Signature", "")
    event_id = request.headers.get("X-Razorpay-Event-Id")
    res, status = process_razorpay_webhook(raw_body=raw_body, signature=signature, event_id_header=event_id)
    return jsonify(res), status


# -----------------------------------------------------------------------------
# WHATSAPP & SMS PATIENT COMMUNICATION ENGINE APIS, WEBHOOKS & ADMIN CENTER
# -----------------------------------------------------------------------------
@app.route("/api/notifications/preferences", methods=["GET", "POST"])
@login_required
def api_notification_preferences():
    """Returns or updates the authenticated patient's WhatsApp/SMS notification preferences and consent."""
    user_id = session["user_id"]
    user = db.session.get(User, user_id)
    pref = get_or_create_preference(
        user_id,
        default_phone=user.phone if user else None,
        auto_consent_if_none=False,
    )

    if request.method == "GET":
        return jsonify({"success": True, "preferences": pref.to_dict()})

    data = request.get_json(silent=True) or {}
    raw_phone = data.get("verified_phone") if "verified_phone" in data else data.get("phone_number")
    if raw_phone is not None:
        cleaned = normalize_phone(raw_phone)
        if cleaned:
            pref.verified_phone = cleaned
            if user and not user.phone:
                user.phone = cleaned

    raw_email = data.get("verified_email")
    if raw_email is not None and "@" in str(raw_email):
        pref.verified_email = str(raw_email).strip().lower()

    bool_fields = [
        "whatsapp_enabled",
        "sms_enabled",
        "email_enabled",
        "sms_fallback_enabled",
        "in_app_enabled",
        "appointment_reminders",
        "medicine_reminders",
        "order_updates",
        "report_updates",
    ]
    for field in bool_fields:
        if field in data:
            setattr(pref, field, bool(data[field]))

    if "consent_given" in data:
        new_consent = bool(data["consent_given"])
        pref.consent_given = new_consent
        if new_consent:
            pref.consent_timestamp = get_utc_now()
            pref.consent_source = data.get("consent_source") or "dashboard_settings"
            pref.opted_out_at = None
        else:
            pref.opted_out_at = get_utc_now()
            pref.consent_source = "dashboard_opt_out"

    pref.updated_at = get_utc_now()
    db.session.commit()
    return jsonify({"success": True, "message": "Notification preferences saved.", "preferences": pref.to_dict()})


@app.route("/api/notifications/history", methods=["GET"])
@login_required
def api_notification_history():
    """Returns the authenticated patient's recent WhatsApp/SMS/in-app delivery logs."""
    user_id = session["user_id"]
    limit = min(int(request.args.get("limit", 30) or 30), 100)
    logs = (
        MessageLog.query.filter_by(user_id=user_id)
        .order_by(MessageLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return jsonify({
        "success": True,
        "logs": [log.to_dict() for log in logs],
    })


@app.route("/api/webhooks/whatsapp", methods=["GET", "POST"])
@csrf.exempt
@limiter.limit("120 per minute")
def api_whatsapp_webhook():
    """
    Meta WhatsApp Cloud API & Twilio WhatsApp Webhook:
    - GET: Hub verification challenge (hub.verify_token).
    - POST: Verifies HMAC-SHA256 X-Hub-Signature-256 when configured, updates MessageLog status,
      and processes STOP / UNSUBSCRIBE opt-out keywords automatically.
    """
    if request.method == "GET":
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge", "")
        expected = (os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN") or "").strip()
        if not expected:
            if app.config.get("IS_PRODUCTION"):
                return jsonify({"success": False, "message": "Webhook verify token not configured."}), 503
            expected = "medinear-wa-verify-token"
        if mode == "subscribe" and token and hmac.compare_digest(token, expected):
            return challenge, 200
        return jsonify({"success": False, "message": "Webhook verification failed."}), 403

    raw_body = request.get_data() or b""
    sig = request.headers.get("X-Hub-Signature-256", "")
    if not verify_whatsapp_webhook_signature(raw_body, sig):
        return jsonify({"success": False, "message": "Invalid webhook signature."}), 403

    payload = request.get_json(silent=True)
    if payload is None:
        payload = request.form.to_dict() if request.form else {}

    updated_logs = 0
    opt_outs = 0

    def _apply_opt_out(phone_raw: str, keyword: str):
        nonlocal opt_outs
        norm = normalize_phone(phone_raw)
        if not norm:
            return
        kw = (keyword or "").strip().upper()
        if kw in ("STOP", "UNSUBSCRIBE", "OPTOUT", "OPT OUT", "CANCEL"):
            prefs = NotificationPreference.query.filter_by(verified_phone=norm).all()
            for p in prefs:
                p.consent_given = False
                p.whatsapp_enabled = False
                p.sms_enabled = False
                p.opted_out_at = get_utc_now()
                p.consent_source = "webhook_stop"
                opt_outs += 1
        elif kw in ("START", "SUBSCRIBE", "RESUME"):
            prefs = NotificationPreference.query.filter_by(verified_phone=norm).all()
            for p in prefs:
                p.consent_given = True
                p.whatsapp_enabled = True
                p.opted_out_at = None
                p.consent_timestamp = get_utc_now()
                p.consent_source = "webhook_start"

    if "MessageSid" in payload or "SmsStatus" in payload or "Body" in payload:
        sid = payload.get("MessageSid") or payload.get("SmsSid")
        st = (payload.get("MessageStatus") or payload.get("SmsStatus") or "").upper()
        if sid and st:
            log = MessageLog.query.filter_by(provider_message_id=sid).first()
            if log:
                log.delivery_status = "DELIVERED" if st in ("DELIVERED", "READ") else ("FAILED" if st in ("FAILED", "UNDELIVERED") else st)
                log.updated_at = get_utc_now()
                updated_logs += 1
        if payload.get("Body") and payload.get("From"):
            _apply_opt_out(str(payload["From"]).replace("whatsapp:", ""), payload["Body"])

    for entry in (payload.get("entry") or []):
        for change in (entry.get("changes") or []):
            val = change.get("value") or {}
            for st_obj in (val.get("statuses") or []):
                mid = st_obj.get("id")
                st = (st_obj.get("status") or "").upper()
                if mid and st:
                    log = MessageLog.query.filter_by(provider_message_id=mid).first()
                    if log:
                        log.delivery_status = "DELIVERED" if st in ("DELIVERED", "READ") else ("FAILED" if st == "FAILED" else "SENT")
                        log.updated_at = get_utc_now()
                        updated_logs += 1
            for msg_obj in (val.get("messages") or []):
                text_body = ((msg_obj.get("text") or {}).get("body") or "").strip()
                sender_from = msg_obj.get("from") or ""
                if text_body and sender_from:
                    _apply_opt_out(sender_from, text_body)

    db.session.commit()
    return jsonify({"success": True, "updated_logs": updated_logs, "opt_outs_processed": opt_outs}), 200


@app.route("/api/webhooks/sms", methods=["POST"])
@csrf.exempt
@limiter.limit("120 per minute")
def api_sms_webhook():
    """SMS gateway delivery receipt & STOP keyword callback endpoint with signature verification."""
    form_params = request.form.to_dict() if request.form else None
    twilio_sig = request.headers.get("X-Twilio-Signature", "")
    token_hdr = request.headers.get("X-SMS-Webhook-Token", "")
    if not verify_sms_webhook_signature(request.url, form_params, twilio_sig, token_hdr):
        return jsonify({"success": False, "message": "Invalid SMS webhook signature."}), 403

    payload = request.get_json(silent=True) or form_params or {}
    msg_id = payload.get("MessageSid") or payload.get("message_id")
    status_val = (payload.get("MessageStatus") or payload.get("status") or "").upper()
    body_text = (payload.get("Body") or payload.get("text") or "").strip().upper()
    from_num = payload.get("From") or payload.get("phone") or ""

    updated = 0
    if msg_id and status_val:
        log = MessageLog.query.filter_by(provider_message_id=msg_id).first()
        if log:
            log.delivery_status = "DELIVERED" if status_val in ("DELIVERED", "SENT_CONFIRMED") else ("FAILED" if status_val in ("FAILED", "UNDELIVERED") else status_val)
            log.updated_at = get_utc_now()
            updated += 1

    opt_outs = 0
    if body_text in ("STOP", "UNSUBSCRIBE", "OPTOUT") and from_num:
        norm = normalize_phone(from_num)
        if norm:
            for p in NotificationPreference.query.filter_by(verified_phone=norm).all():
                p.consent_given = False
                p.sms_enabled = False
                p.whatsapp_enabled = False
                p.opted_out_at = get_utc_now()
                p.consent_source = "sms_webhook_stop"
                opt_outs += 1

    db.session.commit()
    return jsonify({"success": True, "updated": updated, "opt_outs_processed": opt_outs}), 200


@app.route("/admin/notifications")
@admin_required
def admin_notifications_view():
    """Admin Communication Center direct URL returning the Admin Console focused on Comms tab."""
    return redirect(url_for("admin", tab="comms"))


@app.route("/api/admin/notifications/summary", methods=["GET"])
@admin_required
def api_admin_notifications_summary():
    """Admin API returning delivery stats, recent message logs, notification events, and templates."""
    ensure_default_templates()
    wa_cfg = get_whatsapp_config()
    sms_cfg = get_sms_config()
    stats = {
        "total": MessageLog.query.count(),
        "whatsapp": MessageLog.query.filter_by(channel="WHATSAPP").count(),
        "sms": MessageLog.query.filter_by(channel="SMS").count(),
        "in_app": MessageLog.query.filter_by(channel="IN_APP").count(),
        "delivered": MessageLog.query.filter(MessageLog.delivery_status.in_(["SENT", "DELIVERED", "READ"])).count(),
        "failed": MessageLog.query.filter_by(delivery_status="FAILED").count(),
        "wa_provider": wa_cfg.get("provider"),
        "wa_configured": bool(wa_cfg.get("is_configured")),
        "sms_provider": sms_cfg.get("provider"),
        "sms_configured": bool(sms_cfg.get("is_configured")),
    }
    logs = [l.to_dict() for l in MessageLog.query.order_by(MessageLog.created_at.desc()).limit(50).all()]
    events = [e.to_dict() for e in NotificationEvent.query.order_by(NotificationEvent.created_at.desc()).limit(50).all()]
    templates = [t.to_dict() for t in NotificationTemplate.query.order_by(NotificationTemplate.event_type.asc()).all()]
    return jsonify({
        "success": True,
        "stats": stats,
        "logs": logs,
        "events": events,
        "templates": templates,
    })


@app.route("/api/admin/notifications/retry/<int:log_id>", methods=["POST"])
@admin_required
def api_admin_retry_notification(log_id):
    """Admin endpoint to manually retry a failed WhatsApp/SMS MessageLog."""
    res, code = retry_failed_log(log_id)
    return jsonify(res), code


@app.route("/api/admin/notifications/templates/<int:tpl_id>/update", methods=["POST"])
@admin_required
def api_admin_update_notification_template(tpl_id):
    """Admin endpoint to customize WhatsApp/SMS template body, template name, or active state."""
    tpl = db.session.get(NotificationTemplate, tpl_id)
    if not tpl:
        return jsonify({"success": False, "message": "Notification template not found."}), 404

    data = request.get_json(silent=True) or {}
    if "whatsapp_template_name" in data:
        tpl.whatsapp_template_name = (data["whatsapp_template_name"] or "").strip() or tpl.whatsapp_template_name
    if "title_template" in data:
        tpl.title_template = (data["title_template"] or "").strip() or tpl.title_template
    if "sms_template_text" in data:
        tpl.sms_template_text = (data["sms_template_text"] or "").strip() or tpl.sms_template_text
    if "is_active" in data:
        tpl.is_active = bool(data["is_active"])
    tpl.updated_at = get_utc_now()
    db.session.commit()

    return jsonify({"success": True, "message": "Template updated.", "template": tpl.to_dict()})


# -----------------------------------------------------------------------------
# Centralized Error Handlers (No Traceback Leaks)
# -----------------------------------------------------------------------------
@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    if request.is_json or request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "CSRF_ERROR", "message": "CSRF token validation failed."}), 400
    flash("Session security token expired or missing. Please submit the form again.", "warning")
    return redirect(request.referrer or url_for("index"))


@app.errorhandler(429)
def handle_rate_limit(e):
    if request.is_json or request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "RATE_LIMITED", "message": "Too many requests. Please wait a moment."}), 429
    flash("Too many attempts. Please wait a moment and try again.", "warning")
    return redirect(request.referrer or url_for("index"))


@app.errorhandler(500)
def handle_internal_error(e):
    app.logger.exception("Unhandled application error: %s", e)
    db.session.rollback()
    if request.is_json or request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "INTERNAL_ERROR", "message": "An unexpected error occurred."}), 500
    flash("An unexpected error occurred. Please try again.", "danger")
    return redirect(url_for("index"))

# -----------------------------------------------------------------------------
# Main Application Runner
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"
    print("=======================================================")
    print(" MediNear AI — Smart Healthcare Ecosystem")
    print(" Location Engine: Siliguri, West Bengal, India")
    print(" SQLite Database: instance/medinear.db")
    print(f" Serving live at: http://127.0.0.1:{port}")
    print("=======================================================")
    socketio.run(app, host="0.0.0.0", port=port, debug=debug_mode, use_reloader=False, allow_unsafe_werkzeug=True)

