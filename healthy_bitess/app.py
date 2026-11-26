import os, csv, io, secrets
from datetime import timedelta
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import Flask, render_template, request, redirect, url_for, session, flash, Response, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import current_user, LoginManager, UserMixin, login_user, logout_user, login_required
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func, case
import click

app = Flask(__name__)
db_url = os.environ.get("DATABASE_URL", "sqlite:///healthy_bites.db").replace("postgres://", "postgresql://", 1)
if db_url.startswith("postgres"):
    db_url = "postgresql+psycopg2://" + db_url.split("://", 1)[1]
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_hex(16)), SQLALCHEMY_DATABASE_URI=db_url,
    SESSION_COOKIE_HTTPONLY=True, PERMANENT_SESSION_LIFETIME=timedelta(days=90), MAX_CONTENT_LENGTH=4*1024*1024,
    UPLOAD_FOLDER=os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "uploads"), SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=bool(os.environ.get("DATABASE_URL")))
db = SQLAlchemy(app); CSRFProtect(app)
login = LoginManager(app); login.login_view = "admin_login"
IST, UTC = ZoneInfo("Asia/Kolkata"), ZoneInfo("UTC")
STATUSES = ["Pending", "Confirmed", "Processing", "Ready for Dispatch", "Shipped", "Delivered", "Cancelled"]
FREE_ABOVE, CHARGE = int(os.environ.get("FREE_DELIVERY_ABOVE", 500)), int(os.environ.get("DELIVERY_CHARGE", 40))

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True); name = db.Column(db.String(80), unique=True)
class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True); name = db.Column(db.String(120)); price = db.Column(db.Integer)
    description = db.Column(db.Text); stock = db.Column(db.Integer, default=100); available = db.Column(db.Boolean, default=True)
    featured = db.Column(db.Boolean, default=False); category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    category = db.relationship("Category"); image = db.Column(db.String(120))
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True); username = db.Column(db.String(60), unique=True); pw = db.Column(db.String(255))
class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True); code = db.Column(db.String(20), unique=True)
    name = db.Column(db.String(100)); mobile = db.Column(db.String(15)); email = db.Column(db.String(120))
    address = db.Column(db.Text); city = db.Column(db.String(60)); pin = db.Column(db.String(6)); notes = db.Column(db.Text)
    payment_method = db.Column(db.String(10)); upi_ref = db.Column(db.String(40)); payment_status = db.Column(db.String(10), default="Pending")
    status = db.Column(db.String(30), default="Pending"); subtotal = db.Column(db.Integer); delivery = db.Column(db.Integer); total = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow); items = db.relationship("OrderItem", backref="order")
class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True); order_id = db.Column(db.Integer, db.ForeignKey("order.id"))
    product_id = db.Column(db.Integer, db.ForeignKey("product.id")); name = db.Column(db.String(120)); price = db.Column(db.Integer); qty = db.Column(db.Integer)

class Setting(db.Model):
    key = db.Column(db.String(40), primary_key=True); value = db.Column(db.Text)
class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True); name = db.Column(db.String(60)); rating = db.Column(db.Integer); text = db.Column(db.String(500))
    approved = db.Column(db.Boolean, nullable=True); created_at = db.Column(db.DateTime, default=datetime.utcnow)
class Subscriber(db.Model):
    id = db.Column(db.Integer, primary_key=True); email = db.Column(db.String(120), unique=True); created_at = db.Column(db.DateTime, default=datetime.utcnow)

def cfg(k, d=""):
    st = db.session.get(Setting, k); return st.value if st and st.value else os.environ.get(k.upper(), d)
def setcfg(k, v):
    st = db.session.get(Setting, k) or Setting(key=k); st.value = v; db.session.add(st)
def save_image(f):
    if not f or not f.filename: return None
    head = f.stream.read(12); f.stream.seek(0)
    ext = "png" if head[:4] == b"\x89PNG" else "jpg" if head[:2] == b"\xff\xd8" else "webp" if head[:4] == b"RIFF" and head[8:12] == b"WEBP" else None
    if not ext: flash("Images must be PNG, JPG or WEBP."); return None
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    name = secrets.token_hex(8) + "." + ext; f.save(os.path.join(app.config["UPLOAD_FOLDER"], name)); return name
@app.template_filter("ist")
def ist(d): return d.replace(tzinfo=UTC).astimezone(IST).strftime("%d %b %Y, %I:%M %p")
@app.before_request
def keep_session(): session.permanent = True
@app.context_processor
def inject2():
    return dict(WA=cfg("whatsapp"), PHONE=cfg("phone"), UPI=cfg("upi_id"), QR=cfg("upi_qr"), ADDR=cfg("address"), INSTA=cfg("instagram"),
        pimg=lambda p: url_for("static", filename="uploads/" + p.image) if p.image else url_for("ph", i=p.id),
        pend_total=Order.query.filter_by(status="Pending").count() if current_user.is_authenticated else 0)

@login.user_loader
def load_user(i): return db.session.get(User, int(i))

CATALOGUE = {
"Dosa & Idli Batter": [
("Dosa Batter (600gm)", 75, "Ready-to-use dosa batter for crisp, golden dosas at home. Ideal for a quick South Indian breakfast or dinner."),
("Dosa Batter (1200gm)", 150, "Family-size dosa batter for generous servings of thin, crisp dosas. Great for weekend brunches and gatherings."),
("Idli Batter (600gm)", 75, "Idli batter ready to steam into soft, fluffy idlis. Perfect with sambar and chutney for a comforting breakfast."),
("Idli Batter (1200gm)", 150, "Family-size idli batter for batches of soft, spongy idlis. A practical choice for busy households.")],
"Wafers": [
("Kala Miri Banana Wafer (200gm)", 85, "Enjoy the delicious crunch of banana wafers with a distinctive peppery flavour. A tasty snack for your evening cravings."),
("Masala Banana Wafer (200gm)", 80, "Thin, crunchy banana wafers tossed in a spiced masala seasoning. Great with evening tea."),
("Plain Yellow Banana Wafer (200gm)", 100, "Classic yellow banana wafers with a light, crisp bite and simple salty taste. A traditional favourite for fasting-time and tea-time snacking."),
("Salted Potato Wafer (200gm)", 100, "Light, crisp potato wafers with a simple salted finish. Perfect for movie nights and lunchbox treats.")],
"Makhana": [
("Cheese Makhana (100gm)", 210, "Light and crunchy makhana coated with a delicious cheese-inspired flavour, perfect for enjoying during snack time."),
("Cream & Onion Makhana (100gm)", 210, "Crunchy makhana with a creamy, tangy cream-and-onion seasoning. A light bite for work breaks."),
("Masala Makhana (100gm)", 210, "Airy makhana tossed in warm Indian masala spices for a savoury crunch. Great for evening snacking."),
("Salted Makhana (100gm)", 210, "Simple, crunchy makhana with a light salted finish. An easy snack for any time of day.")],
"Mixtures & Savoury Snacks": [
("Soya Sticks (200gm)", 70, "Crunchy, savoury soya sticks with a satisfying bite. A great companion for tea."),
("Bhel Mix (200gm)", 65, "A crunchy bhel mix ready to toss into chaat or enjoy as is. Brings street-snack flavour home."),
("Lemon Bhel (200gm)", 60, "Tangy lemon-flavoured bhel with a zesty crunch. Refreshing for light snacking."),
("Soya Sticks (Chinese Chakli) (200gm)", 90, "Crispy soya sticks in a Chinese chakli style with a bold, savoury taste. A fun twist for snack time."),
("Madras Mixture (200gm)", 65, "A South Indian-style mixture of crunchy savoury bits with a spiced flavour. Perfect for tea-time and travel."),
("Medium Shev (200gm)", 70, "Traditional medium-thickness sev with a crisp, gram-flour crunch. Lovely over chaat or with tea."),
("Tikha Sev (200gm)", 70, "Spicy sev with a fiery kick and crisp texture. For those who love bold flavours."),
("Barik (Nylon) Sev (200gm)", 70, "Fine, delicate nylon sev with a light crunch. Ideal for topping poha, chaat and snacks."),
("Butter Chakli (100gm)", 65, "Crunchy spiral chakli with a rich buttery flavour. A festive-style snack for any day."),
("Butter Chakli Sticks (200gm)", 60, "Crisp buttery chakli in easy-to-munch stick form. Great for sharing with tea."),
("Mini Bhajni Chakli (200gm)", 70, "Bite-sized chakli with the traditional earthy taste of bhajni flour. A savoury crunch for any occasion."),
("Boondi (200gm)", 70, "Small, crisp boondi pearls with a savoury taste. Enjoy on its own or add to raita.")],
"Sweets & Traditional Treats": [
("Kalmi Dates (250gm)", 235, "Soft, naturally sweet kalmi dates with a rich taste. A traditional treat for gifting and festive occasions."),
("Peanut Chikki (200gm)", 75, "A traditional Indian sweet made in a crunchy chikki style, bringing together the classic taste of peanuts and sweetness."),
("Peanut Ladoo (200gm)", 95, "Round peanut ladoos with a nutty flavour and a melt-in-the-mouth feel. A sweet pick for festivals."),
("Rajgira Chikki (200gm)", 75, "Traditional chikki made with rajgira for a light, crunchy bite. A classic Indian sweet snack."),
("Till Ladoo (200gm)", 95, "Sesame ladoos with a rich, nutty taste. Traditionally enjoyed around festive occasions.")]}

def seed():
    db.create_all()
    from sqlalchemy import inspect, text
    if "image" not in [c["name"] for c in inspect(db.engine).get_columns("product")]:
        db.session.execute(text("ALTER TABLE product ADD COLUMN image VARCHAR(120)")); db.session.commit()
    if Product.query.count(): return
    for cname, items in CATALOGUE.items():
        c = Category(name=cname); db.session.add(c); db.session.flush()
        for n, p, d in items: db.session.add(Product(name=n, price=p, description=d, category_id=c.id, featured=p >= 100 or "Chikki" in n))
    db.session.commit()
with app.app_context():
    seed()
    if not User.query.first():
        u, p = os.environ.get("ADMIN_USERNAME"), os.environ.get("ADMIN_PASSWORD")
        if not os.environ.get("DATABASE_URL"): u, p = u or "Kana24", p or "1234"
        if u and p: db.session.add(User(username=u, pw=generate_password_hash(p))); db.session.commit()

@app.cli.command("create-admin")
@click.option("--username", prompt=True)
@click.password_option()
def create_admin(username, password):
    db.session.add(User(username=username, pw=generate_password_hash(password))); db.session.commit(); print("Admin created.")

def cart_items():
    items, sub = [], 0
    for pid, q in session.get("cart", {}).items():
        p = db.session.get(Product, int(pid))
        if p and p.available: items.append((p, q, p.price * q)); sub += p.price * q
    return items, sub, (0 if sub == 0 or sub >= int(cfg("free_above", FREE_ABOVE)) else int(cfg("charge", CHARGE)))

@app.context_processor
def inject():
    return dict(cart_count=sum(session.get("cart", {}).values()), categories=Category.query.all(), STATUSES=STATUSES,
        WA=os.environ.get("WHATSAPP", ""), PHONE=os.environ.get("SHOP_PHONE", ""), UPI=os.environ.get("UPI_ID", ""))

@app.route("/")
@app.route("/shop")
def index():
    c, q = request.args.get("c", type=int), request.args.get("q", "").strip()
    qs = Product.query.filter_by(available=True)
    if c: qs = qs.filter_by(category_id=c)
    if q: qs = qs.filter(Product.name.ilike(f"%{q}%"))
    return render_template("index.html", products=qs.all(), c=c, q=q, home=not (c or q) and request.path == "/", reviews=Review.query.filter_by(approved=True).order_by(Review.id.desc()).limit(6).all())
@app.route("/product/<int:i>")
def product(i): return render_template("product.html", p=db.get_or_404(Product, i))
@app.route("/ph/<int:i>.svg")
def ph(i):
    p = db.get_or_404(Product, i); hue = (i * 37) % 360
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="hsl({hue},35%,88%)"/><text x="200" y="150" text-anchor="middle" font-size="22" fill="#1f4d36" font-family="Georgia">{p.name.split("(")[0].strip()}</text><text x="200" y="185" text-anchor="middle" font-size="14" fill="#8a6d2b">Replace with product photo</text></svg>'
    return Response(svg, mimetype="image/svg+xml")

@app.post("/cart/add")
def cart_add():
    p = db.get_or_404(Product, request.form.get("pid", type=int)); cart = session.get("cart", {})
    cart[str(p.id)] = min(cart.get(str(p.id), 0) + max(1, request.form.get("qty", 1, type=int)), min(p.stock, 20)); session["cart"] = cart
    return redirect(request.referrer or url_for("cart"))
@app.post("/cart/update")
def cart_update():
    cart = session.get("cart", {}); pid = request.form["pid"]; q = request.form.get("qty", 0, type=int)
    if q <= 0: cart.pop(pid, None)
    else: cart[pid] = min(q, 20)
    session["cart"] = cart; return redirect(url_for("cart"))
@app.route("/cart")
def cart():
    items, sub, dl = cart_items(); return render_template("cart.html", items=items, sub=sub, dl=dl, total=sub + dl)

@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    items, sub, dl = cart_items()
    if not items: return redirect(url_for("cart"))
    if request.method == "GET":
        session["ck"] = secrets.token_hex(8); return render_template("checkout.html", sub=sub, dl=dl, total=sub + dl, token=session["ck"], f={})
    f = {k: request.form.get(k, "").strip() for k in "name mobile email address city pin notes payment upi_ref".split()}
    errs = []
    if request.form.get("token") != session.pop("ck", None): return redirect(url_for("cart"))
    if len(f["name"]) < 2: errs.append("Enter your full name.")
    if not (f["mobile"].isdigit() and len(f["mobile"]) == 10): errs.append("Enter a 10-digit mobile number.")
    if len(f["address"]) < 10 or not f["city"]: errs.append("Enter full address and city.")
    if not (f["pin"].isdigit() and len(f["pin"]) == 6): errs.append("Enter a 6-digit PIN code.")
    if f["payment"] not in ("COD", "UPI"): errs.append("Choose a payment method.")
    if f["payment"] == "UPI" and len(f["upi_ref"]) < 6: errs.append("Enter your UPI payment reference number.")
    for p, q, _ in items:
        if p.stock < q: errs.append(f"Only {p.stock} of {p.name} in stock.")
    if errs:
        for e in errs: flash(e)
        session["ck"] = secrets.token_hex(8); return render_template("checkout.html", sub=sub, dl=dl, total=sub + dl, token=session["ck"], f=f)
    o = Order(code="HB" + datetime.now(IST).strftime("%y%m%d") + secrets.token_hex(2).upper(), name=f["name"], mobile=f["mobile"], email=f["email"],
        address=f["address"], city=f["city"], pin=f["pin"], notes=f["notes"], payment_method=f["payment"], upi_ref=f["upi_ref"] if f["payment"] == "UPI" else "",
        subtotal=sub, delivery=dl, total=sub + dl)
    for p, q, _ in items: p.stock -= q; o.items.append(OrderItem(product_id=p.id, name=p.name, price=p.price, qty=q))
    db.session.add(o); db.session.commit(); session.pop("cart", None); session["my_orders"] = session.get("my_orders", []) + [o.code]
    return redirect(url_for("success", code=o.code))
@app.route("/success/<code>")
def success(code):
    o = Order.query.filter_by(code=code).first_or_404()
    wa = f"https://wa.me/{cfg('whatsapp')}?text=Hi Healthy Bites, my order ID is {o.code}. Total ₹{o.total}."
    return render_template("success.html", o=o, wa=wa)
@app.route("/track", methods=["GET", "POST"])
def track():
    o = None
    if request.method == "POST":
        o = Order.query.filter_by(code=request.form.get("code", "").strip().upper(), mobile=request.form.get("mobile", "").strip()).first()
        if not o: flash("No order found for that ID and mobile number.")
        else: session["my_orders"] = list(dict.fromkeys(session.get("my_orders", []) + [o.code]))
    return render_template("track.html", o=o)
@app.route("/<page>")
def static_page(page):
    if page in ("about", "contact", "privacy", "terms"): return render_template(page + ".html")
    abort(404)
@app.route("/robots.txt")
def robots(): return Response(f"User-agent: *\nDisallow: /admin\nSitemap: {request.url_root}sitemap.xml\n", mimetype="text/plain")
@app.route("/sitemap.xml")
def sitemap():
    u = [url_for("index", _external=True)] + [url_for("product", i=p.id, _external=True) for p in Product.query.filter_by(available=True)]
    return Response('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{x}</loc></url>" for x in u) + "</urlset>", mimetype="application/xml")

# ---------- admin ----------
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        u = User.query.filter_by(username=request.form.get("username", "")).first()
        if u and check_password_hash(u.pw, request.form.get("password", "")): login_user(u); return redirect(url_for("admin"))
        flash("Invalid username or password.")
    return render_template("admin_login.html")
@app.route("/admin/logout")
@login_required
def admin_logout(): logout_user(); return redirect(url_for("admin_login"))

def start(kind):
    n = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    s = {"day": n, "month": n.replace(day=1), "year": n.replace(month=1, day=1)}[kind]
    return s.astimezone(UTC).replace(tzinfo=None)
def filt(s, e=None):
    f = [Order.status != "Cancelled", Order.created_at >= s]
    return f + ([Order.created_at < e] if e else [])
def agg(s, e=None):
    f = filt(s, e); S = db.session
    return (Order.query.filter(*f).count(), S.query(func.coalesce(func.sum(Order.total), 0)).filter(*f, Order.payment_status == "Paid").scalar(),
            S.query(func.coalesce(func.sum(OrderItem.qty), 0)).join(Order).filter(*f).scalar())
def pq(s, e=None):
    r = db.session.query(OrderItem.product_id, func.sum(OrderItem.qty), func.sum(case((Order.payment_status == "Paid", OrderItem.price * OrderItem.qty), else_=0))).join(Order).filter(*filt(s, e)).group_by(OrderItem.product_id).all()
    return {a: (int(b), int(c or 0)) for a, b, c in r}

@app.route("/admin")
@login_required
def admin():
    q, st = request.args.get("q", "").strip(), request.args.get("status", "")
    oq = Order.query
    if q: oq = oq.filter(db.or_(Order.code.ilike(f"%{q}%"), Order.name.ilike(f"%{q}%"), Order.mobile.like(f"%{q}%")))
    if st: oq = oq.filter_by(status=st)
    d, m, y = start("day"), start("month"), start("year")
    pend = Order.query.filter(Order.status == "Pending", Order.created_at >= d).count()
    sc = dict(db.session.query(Order.status, func.count()).group_by(Order.status).all())
    al = pq(datetime(2000, 1, 1)); top = sorted(al.items(), key=lambda x: -x[1][0])[:6]
    daily = []
    for k in range(13, -1, -1):
        a = d - __import__("datetime").timedelta(days=k); b = a + __import__("datetime").timedelta(days=1)
        daily.append([(a.replace(tzinfo=UTC).astimezone(IST)).strftime("%d %b"), agg(a, b)[1]])
    now = datetime.now(IST); ms = lambda yr, mo: datetime(yr, mo, 1, tzinfo=IST).astimezone(UTC).replace(tzinfo=None); months = []
    for k in range(11, -1, -1):
        yy, mm = now.year, now.month - k
        while mm <= 0: mm += 12; yy -= 1
        ny, nm = (yy + 1, 1) if mm == 12 else (yy, mm + 1); months.append([datetime(yy, mm, 1).strftime("%b %y"), agg(ms(yy, mm), ms(ny, nm))[1]])
    years = [[str(yr), agg(ms(yr, 1), ms(yr + 1, 1))[1]] for yr in range(now.year - 2, now.year + 1)]
    return render_template("admin.html", months=months, years=years, allp=[(db.session.get(Product, i).name, v[0]) for i, v in al.items()], orders=oq.order_by(Order.id.desc()).limit(100).all(), q=q, st=st, today=agg(d), month=agg(m), year=agg(y), pend=pend,
        customers=db.session.query(func.count(func.distinct(Order.mobile))).scalar(), nprod=Product.query.count(),
        low=Product.query.filter(Product.stock <= 10).all(), sc=sc, daily=daily, top=[(db.session.get(Product, i).name, v[0]) for i, v in top])
@app.post("/admin/order/<int:i>")
@login_required
def admin_order(i):
    o = db.get_or_404(Order, i); s = request.form.get("status")
    if s in STATUSES:
        if s == "Cancelled" and o.status != "Cancelled":
            for it in o.items:
                p = db.session.get(Product, it.product_id); p and setattr(p, "stock", p.stock + it.qty)
        o.status = s
        if s == "Delivered" and o.payment_method == "COD": o.payment_status = "Paid"
    if request.form.get("paid"): o.payment_status = "Paid"
    db.session.commit(); return redirect(request.referrer or url_for("admin"))
@app.route("/admin/invoice/<int:i>")
@login_required
def invoice(i): return render_template("invoice.html", o=db.get_or_404(Order, i))
@app.route("/admin/products", methods=["GET", "POST"])
@login_required
def admin_products():
    if request.method == "POST":
        f = request.form; p = db.session.get(Product, f.get("id", type=int)) if f.get("id") else Product()
        p.name, p.description = f["name"], f["description"]; p.price, p.stock = max(0, int(f["price"])), max(0, int(f["stock"]))
        p.category_id, p.available, p.featured = int(f["category_id"]), "available" in f, "featured" in f
        im = save_image(request.files.get("image")); p.image = im or p.image
        db.session.add(p); db.session.commit(); flash("Saved."); return redirect(url_for("admin_products"))
    return render_template("admin_products.html", products=Product.query.order_by(Product.category_id, Product.id).all())
@app.route("/admin/analytics")
@login_required
def analytics():
    def rng(k):
        a, b = request.args.get("from"), request.args.get("to")
        return (datetime.strptime(a, "%Y-%m-%d").replace(tzinfo=IST).astimezone(UTC).replace(tzinfo=None), None if not b else
                datetime.strptime(b, "%Y-%m-%d").replace(tzinfo=IST).astimezone(UTC).replace(tzinfo=None) + __import__("datetime").timedelta(days=1)) if a else None
    t, mo, y, al = pq(start("day")), pq(start("month")), pq(start("year")), pq(datetime(2000, 1, 1)); cr = rng(0)
    cu = pq(*cr) if cr else None
    rows = [(p, t.get(p.id, (0, 0))[0], mo.get(p.id, (0, 0))[0], y.get(p.id, (0, 0))[0], al.get(p.id, (0, 0)), cu.get(p.id, (0, 0)) if cu else None) for p in Product.query.all()]
    if request.args.get("csv"):
        out = io.StringIO(); w = csv.writer(out); w.writerow(["Product", "Today", "Month", "Year", "Lifetime Qty", "Paid Revenue (INR)", "Custom Qty", "Custom Revenue"])
        for p, a, b, c, d, e in rows: w.writerow([p.name, a, b, c, d[0], d[1], e[0] if e else "", e[1] if e else ""])
        return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=product_sales.csv"})
    if request.args.get("xlsx"):
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.append(["Product", "Today", "Month", "Year", "Lifetime Qty", "Paid Revenue (INR)"])
        for p, a, b, c, d, e in rows: ws.append([p.name, a, b, c, d[0], d[1]])
        bio = io.BytesIO(); wb.save(bio)
        return Response(bio.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=product_sales.xlsx"})
    return render_template("analytics.html", rows=rows, custom=bool(cr))


# ---------- customer extras ----------
@app.route("/my-orders")
def my_orders():
    codes = session.get("my_orders", [])
    return render_template("my_orders.html", orders=Order.query.filter(Order.code.in_(codes)).order_by(Order.id.desc()).all() if codes else [])
@app.post("/review")
def review():
    n, t, rt = request.form.get("name", "").strip()[:60], request.form.get("text", "").strip()[:500], request.form.get("rating", type=int)
    if len(n) < 2 or len(t) < 5 or rt not in range(1, 6): flash("Enter your name, a rating (1-5) and a short review.")
    else: db.session.add(Review(name=n, text=t, rating=rt)); db.session.commit(); flash("Thank you! Your review will appear after approval.")
    return redirect(url_for("index") + "#reviews")
@app.post("/subscribe")
def subscribe():
    e = request.form.get("email", "").strip().lower()
    if "@" in e and "." in e and len(e) < 120:
        if not Subscriber.query.filter_by(email=e).first(): db.session.add(Subscriber(email=e)); db.session.commit()
        flash("You are subscribed. Thank you!")
    else: flash("Enter a valid email address.")
    return redirect(request.referrer or "/")

# ---------- more admin ----------
@app.route("/admin/settings", methods=["GET", "POST"])
@login_required
def admin_settings():
    if request.method == "POST":
        for k in "upi_id whatsapp phone address instagram free_above charge".split(): setcfg(k, request.form.get(k, "").strip())
        im = save_image(request.files.get("upi_qr"))
        if im: setcfg("upi_qr", im)
        db.session.commit(); flash("Settings saved."); return redirect(url_for("admin_settings"))
    return render_template("admin_settings.html", c=cfg)
@app.post("/admin/product/<int:i>/delete")
@login_required
def delete_product(i):
    p = db.get_or_404(Product, i)
    if OrderItem.query.filter_by(product_id=i).first(): p.available = False; flash("This product has orders, so it was hidden instead of deleted.")
    else: db.session.delete(p); flash("Product deleted.")
    db.session.commit(); return redirect(url_for("admin_products"))
@app.route("/admin/categories", methods=["GET", "POST"])
@login_required
def admin_categories():
    if request.method == "POST":
        a, n, i = request.form.get("action"), request.form.get("name", "").strip(), request.form.get("id", type=int)
        if a == "add" and n: db.session.add(Category(name=n))
        elif a == "rename" and n: db.get_or_404(Category, i).name = n
        elif a == "delete":
            if Product.query.filter_by(category_id=i).count(): flash("Move or delete this category's products first.")
            else: db.session.delete(db.get_or_404(Category, i))
        try: db.session.commit()
        except Exception: db.session.rollback(); flash("That category name already exists.")
        return redirect(url_for("admin_categories"))
    return render_template("admin_categories.html", counts={c.id: Product.query.filter_by(category_id=c.id).count() for c in Category.query.all()})
@app.route("/admin/customers")
@login_required
def admin_customers():
    rows = db.session.query(Order.mobile, func.max(Order.name), func.count(), func.sum(Order.total), func.max(Order.city)).filter(Order.status != "Cancelled").group_by(Order.mobile).all()
    return render_template("admin_customers.html", rows=rows, subs=Subscriber.query.order_by(Subscriber.id.desc()).all())
@app.route("/admin/reviews", methods=["GET", "POST"])
@login_required
def admin_reviews():
    if request.method == "POST":
        rv = db.get_or_404(Review, request.form.get("id", type=int)); a = request.form.get("action")
        if a == "delete": db.session.delete(rv)
        else: rv.approved = (a == "approve")
        db.session.commit(); return redirect(url_for("admin_reviews"))
    return render_template("admin_reviews.html", reviews=Review.query.order_by(Review.approved.isnot(None), Review.id.desc()).all())

if __name__ == "__main__": app.run(debug=True)
