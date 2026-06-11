from flask import Flask, render_template, request, redirect, url_for, jsonify, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date, timedelta
from functools import wraps
import json
import math

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///heshima.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'heshima-dignity-2026-nairobi-kenya'

db = SQLAlchemy(app)

# ═══════════════════════════════
# DATABASE MODELS
# ═══════════════════════════════

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=True)
    password_hash = db.Column(db.String(256), nullable=False)
    business_name = db.Column(db.String(150))
    business_type = db.Column(db.String(100))
    location = db.Column(db.String(150))
    country = db.Column(db.String(100), default='Kenya')
    daily_income = db.Column(db.Float, default=0)
    heshima_score = db.Column(db.Float, default=0)
    is_verified = db.Column(db.Boolean, default=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sales = db.relationship('Sale', backref='user', lazy=True)
    loans = db.relationship('LoanApplication', backref='user', lazy=True)
    savings = db.relationship('Saving', backref='user', lazy=True)
    reviews = db.relationship('CommunityReview', backref='reviewed_user', lazy=True, foreign_keys='CommunityReview.reviewed_id')

class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(300))
    category = db.Column(db.String(100))
    payment_method = db.Column(db.String(50), default='cash')
    sale_date = db.Column(db.Date, default=date.today)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Saving(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    goal = db.Column(db.String(200))
    saving_date = db.Column(db.Date, default=date.today)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class LoanApplication(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    purpose = db.Column(db.String(300))
    duration_months = db.Column(db.Integer, default=6)
    heshima_score_at_time = db.Column(db.Float)
    status = db.Column(db.String(50), default='pending')
    officer_notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class CommunityReview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    reviewed_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Insight(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200))
    content = db.Column(db.Text)
    category = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

with app.app_context():
    db.create_all()

# ═══════════════════════════════
# HESHIMA SCORE ENGINE
# ═══════════════════════════════

def calculate_heshima_score(user_id):
    user = User.query.get(user_id)
    if not user:
        return 0

    score = 300

    # Sales consistency (max 150 points)
    total_sales = Sale.query.filter_by(user_id=user_id).count()
    if total_sales >= 90:
        score += 150
    elif total_sales >= 30:
        score += 100
    elif total_sales >= 10:
        score += 60
    elif total_sales >= 3:
        score += 30

    # Income level (max 100 points)
    daily = user.daily_income
    if daily >= 2000:
        score += 100
    elif daily >= 1000:
        score += 75
    elif daily >= 500:
        score += 50
    elif daily >= 200:
        score += 25

    # Savings discipline (max 100 points)
    total_savings = Saving.query.filter_by(user_id=user_id).count()
    if total_savings >= 30:
        score += 100
    elif total_savings >= 10:
        score += 70
    elif total_savings >= 3:
        score += 40

    # Community reputation (max 100 points)
    reviews = CommunityReview.query.filter_by(reviewed_id=user_id).all()
    if reviews:
        avg_rating = sum(r.rating for r in reviews) / len(reviews)
        score += int(avg_rating * 20)

    # Loan repayment history (max 150 points)
    completed_loans = LoanApplication.query.filter_by(
        user_id=user_id, status='repaid').count()
    score += completed_loans * 50

    final_score = min(score, 900)

    # Update user's score
    user.heshima_score = final_score
    db.session.commit()

    return final_score

def get_score_tier(score):
    if score >= 750:
        return {'tier': 'GOLD', 'color': '#FFD700', 'emoji': '🥇', 'description': 'Excellent — Premium loan access'}
    elif score >= 600:
        return {'tier': 'SILVER', 'color': '#C0C0C0', 'emoji': '🥈', 'description': 'Good — Standard loan access'}
    elif score >= 450:
        return {'tier': 'BRONZE', 'color': '#CD7F32', 'emoji': '🥉', 'description': 'Fair — Limited loan access'}
    else:
        return {'tier': 'BUILDING', 'color': '#4CAF50', 'emoji': '🌱', 'description': 'Growing — Keep recording sales!'}

def get_ai_advice(user):
    advice = []
    score = user.heshima_score

    total_sales = Sale.query.filter_by(user_id=user.id).count()
    total_savings = Saving.query.filter_by(user_id=user.id).count()
    reviews = CommunityReview.query.filter_by(reviewed_id=user.id).count()

    if total_sales < 10:
        advice.append({
            'icon': '📊',
            'title': 'Record More Sales',
            'text': f'You have {total_sales} sales recorded. Record at least 30 to unlock better loan rates. Each sale builds your Heshima Score.',
            'priority': 'high'
        })

    if total_savings < 5:
        advice.append({
            'icon': '💰',
            'title': 'Start Saving Daily',
            'text': 'Even KES 50 daily adds up to KES 1,500 monthly. Regular savers get 40+ points on their Heshima Score.',
            'priority': 'high'
        })

    if reviews < 3:
        advice.append({
            'icon': '⭐',
            'title': 'Build Your Reputation',
            'text': 'Ask 3 fellow vendors or customers to review your business. Community reviews add up to 100 points to your score.',
            'priority': 'medium'
        })

    if score >= 600:
        advice.append({
            'icon': '🎉',
            'title': 'You Qualify for a Loan!',
            'text': f'Your Heshima Score of {score:.0f} qualifies you for loans up to KES {score * 100:,.0f}. Apply now!',
            'priority': 'opportunity'
        })

    if not advice:
        advice.append({
            'icon': '✅',
            'title': 'Great Work!',
            'text': 'You are building a strong financial identity. Keep recording sales and saving daily to reach Gold tier.',
            'priority': 'low'
        })

    return advice

# ═══════════════════════════════
# AUTH DECORATOR
# ═══════════════════════════════

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        user = User.query.get(session['user_id'])
        if not user or not user.is_admin:
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated

# ═══════════════════════════════
# ROUTES — PUBLIC
# ═══════════════════════════════

@app.route('/')
def index():
    total_users = User.query.filter_by(is_admin=False).count()
    total_sales_amount = db.session.query(
        db.func.sum(Sale.amount)).scalar() or 0
    total_loans = LoanApplication.query.count()
    total_savings = db.session.query(
        db.func.sum(Saving.amount)).scalar() or 0
    return render_template('index.html',
        total_users=total_users,
        total_sales=total_sales_amount,
        total_loans=total_loans,
        total_savings=total_savings)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        phone = request.form['phone'].strip()
        existing = User.query.filter_by(phone=phone).first()
        if existing:
            flash('Phone number already registered. Please login.', 'error')
            return redirect(url_for('login'))

        user = User(
            full_name=request.form['full_name'].strip(),
            phone=phone,
            email=request.form.get('email', '').strip() or None,
            password_hash=generate_password_hash(request.form['password']),
            business_name=request.form['business_name'].strip(),
            business_type=request.form['business_type'],
            location=request.form['location'].strip(),
            country=request.form.get('country', 'Kenya'),
            daily_income=float(request.form.get('daily_income', 0))
        )
        db.session.add(user)
        db.session.commit()

        score = calculate_heshima_score(user.id)

        session['user_id'] = user.id
        session['user_name'] = user.full_name
        flash(f'Welcome to Heshima, {user.full_name}! Your journey to financial dignity begins now.', 'success')
        return redirect(url_for('home'))

    return render_template('auth/register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        phone = request.form['phone'].strip()
        password = request.form['password']
        user = User.query.filter_by(phone=phone).first()

        if user and check_password_hash(user.password_hash, password):
            session['user_id'] = user.id
            session['user_name'] = user.full_name
            calculate_heshima_score(user.id)
            if user.is_admin:
                return redirect(url_for('admin_dashboard'))
            return redirect(url_for('home'))
        else:
            flash('Invalid phone or password. Please try again.', 'error')

    return render_template('auth/login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

# ═══════════════════════════════
# ROUTES — USER DASHBOARD
# ═══════════════════════════════

@app.route('/home')
@login_required
def home():
    user = User.query.get(session['user_id'])
    score = calculate_heshima_score(user.id)
    tier = get_score_tier(score)
    advice = get_ai_advice(user)

    recent_sales = Sale.query.filter_by(
        user_id=user.id).order_by(
        Sale.created_at.desc()).limit(5).all()

    today_sales = db.session.query(
        db.func.sum(Sale.amount)).filter_by(
        user_id=user.id).filter(
        Sale.sale_date == date.today()).scalar() or 0

    week_ago = date.today() - timedelta(days=7)
    week_sales = db.session.query(
        db.func.sum(Sale.amount)).filter_by(
        user_id=user.id).filter(
        Sale.sale_date >= week_ago).scalar() or 0

    total_savings = db.session.query(
        db.func.sum(Saving.amount)).filter_by(
        user_id=user.id).scalar() or 0

    return render_template('dashboard/home.html',
        user=user,
        score=score,
        tier=tier,
        advice=advice,
        recent_sales=recent_sales,
        today_sales=today_sales,
        week_sales=week_sales,
        total_savings=total_savings)

@app.route('/sales', methods=['GET', 'POST'])
@login_required
def sales():
    user = User.query.get(session['user_id'])
    if request.method == 'POST':
        sale = Sale(
            user_id=user.id,
            amount=float(request.form['amount']),
            description=request.form.get('description', ''),
            category=request.form.get('category', 'General'),
            payment_method=request.form.get('payment_method', 'cash')
        )
        db.session.add(sale)
        db.session.commit()
        calculate_heshima_score(user.id)
        flash(f'Sale of KES {float(request.form["amount"]):,.0f} recorded! Your Heshima Score is growing.', 'success')
        return redirect(url_for('sales'))

    all_sales = Sale.query.filter_by(
        user_id=user.id).order_by(
        Sale.created_at.desc()).all()

    total = sum(s.amount for s in all_sales)
    today = sum(s.amount for s in all_sales if s.sale_date == date.today())

    return render_template('dashboard/sales.html',
        user=user, sales=all_sales, total=total, today=today)

@app.route('/savings', methods=['GET', 'POST'])
@login_required
def savings():
    user = User.query.get(session['user_id'])
    if request.method == 'POST':
        saving = Saving(
            user_id=user.id,
            amount=float(request.form['amount']),
            goal=request.form.get('goal', 'General savings')
        )
        db.session.add(saving)
        db.session.commit()
        calculate_heshima_score(user.id)
        flash('Savings recorded! Every shilling builds your future.', 'success')
        return redirect(url_for('savings'))

    all_savings = Saving.query.filter_by(
        user_id=user.id).order_by(
        Saving.created_at.desc()).all()

    total = sum(s.amount for s in all_savings)
    return render_template('dashboard/savings.html',
        user=user, savings=all_savings, total=total)

@app.route('/score')
@login_required
def score_page():
    user = User.query.get(session['user_id'])
    score = calculate_heshima_score(user.id)
    tier = get_score_tier(score)
    advice = get_ai_advice(user)
    max_loan = score * 100

    total_sales = Sale.query.filter_by(user_id=user.id).count()
    total_savings = Saving.query.filter_by(user_id=user.id).count()
    reviews = CommunityReview.query.filter_by(reviewed_id=user.id).count()

    return render_template('dashboard/score.html',
        user=user, score=score, tier=tier, advice=advice,
        max_loan=max_loan, total_sales=total_sales,
        total_savings=total_savings, reviews=reviews)

@app.route('/loans', methods=['GET', 'POST'])
@login_required
def loans():
    user = User.query.get(session['user_id'])
    score = calculate_heshima_score(user.id)

    if request.method == 'POST':
        amount = float(request.form['amount'])
        max_allowed = score * 100

        if amount > max_allowed:
            flash(f'Your current Heshima Score allows loans up to KES {max_allowed:,.0f}. Build your score first!', 'error')
            return redirect(url_for('loans'))

        loan = LoanApplication(
            user_id=user.id,
            amount=amount,
            purpose=request.form['purpose'],
            duration_months=int(request.form.get('duration', 6)),
            heshima_score_at_time=score,
            status='pending'
        )
        db.session.add(loan)
        db.session.commit()
        flash('Loan application submitted! A loan officer will review within 24 hours.', 'success')
        return redirect(url_for('loans'))

    my_loans = LoanApplication.query.filter_by(
        user_id=user.id).order_by(
        LoanApplication.created_at.desc()).all()

    return render_template('dashboard/loans.html',
        user=user, score=score, loans=my_loans,
        max_loan=score * 100)

@app.route('/community', methods=['GET', 'POST'])
@login_required
def community():
    user = User.query.get(session['user_id'])

    if request.method == 'POST':
        reviewed_id = int(request.form['reviewed_id'])
        existing = CommunityReview.query.filter_by(
            reviewer_id=user.id,
            reviewed_id=reviewed_id).first()

        if existing:
            flash('You have already reviewed this business.', 'error')
        else:
            review = CommunityReview(
                reviewer_id=user.id,
                reviewed_id=reviewed_id,
                rating=int(request.form['rating']),
                comment=request.form.get('comment', '')
            )
            db.session.add(review)
            db.session.commit()
            calculate_heshima_score(reviewed_id)
            flash('Review submitted! You helped build someone\'s financial identity.', 'success')

        return redirect(url_for('community'))

    vendors = User.query.filter(
        User.id != user.id,
        User.is_admin == False).order_by(
        User.heshima_score.desc()).limit(20).all()

    return render_template('dashboard/community.html',
        user=user, vendors=vendors)

@app.route('/profile')
@login_required
def profile():
    user = User.query.get(session['user_id'])
    score = calculate_heshima_score(user.id)
    tier = get_score_tier(score)
    total_sales = Sale.query.filter_by(user_id=user.id).count()
    total_savings_amount = db.session.query(
        db.func.sum(Saving.amount)).filter_by(
        user_id=user.id).scalar() or 0
    reviews = CommunityReview.query.filter_by(reviewed_id=user.id).all()
    avg_rating = sum(r.rating for r in reviews) / len(reviews) if reviews else 0

    return render_template('dashboard/profile.html',
        user=user, score=score, tier=tier,
        total_sales=total_sales,
        total_savings=total_savings_amount,
        reviews=reviews, avg_rating=avg_rating)

# ═══════════════════════════════
# AI CHAT ENDPOINT
# ═══════════════════════════════

@app.route('/api/chat', methods=['POST'])
@login_required
def api_chat():
    user = User.query.get(session['user_id'])
    message = request.json.get('message', '').lower().strip()
    score = user.heshima_score

    responses = {
        'score': f'Your Heshima Score is {score:.0f}. {get_score_tier(score)["description"]}. To improve it: record daily sales, save consistently, and get community reviews.',
        'loan': f'Based on your Heshima Score of {score:.0f}, you qualify for loans up to KES {score * 100:,.0f}. Go to the Loans section to apply. A human officer reviews every application.',
        'save': 'Saving daily is the fastest way to build your score. Even KES 50 per day = KES 1,500 per month = 40 points on your Heshima Score. Go to Savings to record.',
        'fraud': 'Protect yourself: Never share your PIN with anyone. If suspicious, call *#700# immediately to freeze. We will NEVER ask for your password.',
        'improve': 'Three fastest ways to improve your score: 1) Record every sale daily. 2) Save at least 10% of income. 3) Ask customers and fellow vendors to review your business.',
        'harvest': 'Planning for harvest season? Build your savings now so you can restock when prices are lowest. March/April and September/October are peak seasons in Kenya.',
        'mpesa': 'Link your M-Pesa activity to boost your score. In your profile, select "Connect M-Pesa" to allow us to verify your transaction history.',
        'help': 'I can help with: score questions, loan eligibility, savings tips, fraud protection, harvest planning, and business advice. What do you need?',
    }

    response = "Habari! Ask me about your score, loans, savings, or business tips. Type 'help' to see what I can do for you."
    for keyword, resp in responses.items():
        if keyword in message:
            response = resp
            break

    return jsonify({
        'response': response,
        'score': score,
        'tier': get_score_tier(score)['tier']
    })

# ═══════════════════════════════
# ADMIN ROUTES
# ═══════════════════════════════

@app.route('/admin')
@admin_required
def admin_dashboard():
    total_users = User.query.filter_by(is_admin=False).count()
    total_sales = db.session.query(db.func.sum(Sale.amount)).scalar() or 0
    total_savings = db.session.query(db.func.sum(Saving.amount)).scalar() or 0
    pending_loans = LoanApplication.query.filter_by(status='pending').count()

    recent_users = User.query.filter_by(
        is_admin=False).order_by(
        User.created_at.desc()).limit(10).all()

    pending_loan_list = LoanApplication.query.filter_by(
        status='pending').order_by(
        LoanApplication.created_at.desc()).all()

    return render_template('admin/dashboard.html',
        total_users=total_users,
        total_sales=total_sales,
        total_savings=total_savings,
        pending_loans=pending_loans,
        recent_users=recent_users,
        pending_loan_list=pending_loan_list)

@app.route('/admin/loan/<int:loan_id>/<action>')
@admin_required
def process_loan(loan_id, action):
    loan = LoanApplication.query.get_or_404(loan_id)
    if action == 'approve':
        loan.status = 'approved'
        flash(f'Loan of KES {loan.amount:,.0f} approved!', 'success')
    elif action == 'reject':
        loan.status = 'rejected'
        flash('Loan rejected.', 'info')
    db.session.commit()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/setup')
def admin_setup():
    existing = User.query.filter_by(phone='0700000000').first()
    if not existing:
        admin = User(
            full_name='Heshima Admin',
            phone='0700000000',
            password_hash=generate_password_hash('heshima2026admin'),
            business_name='Heshima HQ',
            business_type='Administration',
            location='Nairobi, Kenya',
            is_admin=True,
            is_verified=True
        )
        db.session.add(admin)
        db.session.commit()
        return 'Admin created. Phone: 0700000000 | Password: heshima2026admin'
    return 'Admin already exists.'

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
