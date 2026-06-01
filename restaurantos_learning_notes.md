# RestaurantOS — Learning Notes

**Project:** `joyaljosepaulm05-debug/restaurantos`
**Stack:** Django REST Framework · PostgreSQL · JWT Auth · Python
**Structure:** Two sub-projects — `restaurant_os` (Django backend API) and `restaurant-pos` (frontend, linked as a git submodule)

---

## 1. Project Architecture at a Glance

```
restaurantos/
├── restaurant_os/           ← Django backend (REST API)
│   ├── apps/                ← All Django apps live here
│   │   ├── accounts/        ← Auth, Users, Branches
│   │   ├── inventory/       ← Menu items, stock management
│   │   ├── billing/         ← Sales, payments, receipts
│   │   ├── members/         ← Loyalty members & credit ledger
│   │   ├── attendance/      ← Staff shifts & check-in/out
│   │   ├── analytics/       ← Reporting & dashboards
│   │   └── admin_panel/     ← Owner-only admin + audit log
│   ├── services/            ← Business logic layer (separate from views)
│   │   ├── sales_service.py
│   │   ├── inventory_service.py
│   │   ├── receipt_service.py
│   │   ├── analytics_service.py
│   │   ├── credit_service.py
│   │   └── attendance_service.py
│   ├── config/
│   │   └── settings/
│   │       ├── base.py      ← Shared settings
│   │       ├── development.py
│   │       └── production.py
│   └── manage.py
└── restaurant-pos/          ← Frontend (git submodule)
```

### Key Architectural Pattern: Services Layer
Views handle HTTP; services handle business logic. This keeps views thin:
```python
# View just delegates:
sale = SalesService.create_sale(branch, billed_by, items_data, ...)

# Service does the heavy lifting:
# - validates stock, calculates totals, writes DB, deducts inventory
```
This makes testing easier and keeps logic reusable.

---

## 2. Custom User Model with Roles

### What & Why
Django's default `User` model uses a `username`. Here, `email` is the login field. To do this, you extend `AbstractBaseUser`.

```python
class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        OWNER     = 'OWNER', 'Owner'
        MANAGER   = 'MANAGER', 'Manager'
        BILLING   = 'BILLING', 'Billing Staff'
        INVENTORY = 'INVENTORY', 'Inventory Staff'

    email     = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    role      = models.CharField(max_length=20, choices=Role.choices)
    branch    = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True)
    face_encoding = models.JSONField(null=True, blank=True)  # for face-recognition attendance

    USERNAME_FIELD = 'email'       # ← use email to log in
    REQUIRED_FIELDS = ['full_name']

    objects = UserManager()        # ← custom manager required
```

**Important:** When using a custom user model, set `AUTH_USER_MODEL = 'accounts.User'` in settings — and do this before the first migration. Changing it later is very painful.

### `models.TextChoices`
A clean Django way to define fixed options for a CharField:
```python
class Role(models.TextChoices):
    OWNER = 'OWNER', 'Owner'   # (DB value, Human-readable label)

user.get_role_display()        # returns "Owner"
User.Role.choices              # [('OWNER', 'Owner'), ...]
```

---

## 3. JWT Authentication (with Token Blacklisting)

The project uses `djangorestframework-simplejwt`.

### Settings
```python
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=8),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,        # new refresh token on each use
    'BLACKLIST_AFTER_ROTATION': True,     # old refresh token becomes invalid
}
```

### Custom Login Response
The `CustomTokenObtainSerializer` extends the default one to inject user data into the token response — so the frontend doesn't need a separate `/me` call just to know who's logged in:
```python
class CustomTokenObtainSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)    # gets access + refresh tokens
        user = self.user
        data['user'] = {                  # attach user info to the response
            'id': user.id,
            'email': user.email,
            'role': user.role,
            'branch_name': user.branch.name if user.branch else None,
        }
        return data
```

### Logout = Blacklist the Refresh Token
```python
class LogoutView(APIView):
    def post(self, request):
        token = RefreshToken(request.data.get('refresh'))
        token.blacklist()   # marks this token as used/invalid
```
Access tokens can't be revoked (they're stateless), but blacklisting the refresh token prevents getting new access tokens.

---

## 4. Custom Permissions

DRF's permission system lets you gate views by role. Each class has a `has_permission` method:

```python
class IsOwner(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'OWNER'

class IsSameBranch(BasePermission):
    """Object-level: staff can only see their own branch's data."""
    def has_object_permission(self, request, view, obj):
        if request.user.role == 'OWNER':
            return True   # owners bypass branch isolation
        return obj.branch == request.user.branch
```

Applied in views:
```python
class AdminUserListCreateView(APIView):
    permission_classes = [IsOwner]   # only owners can reach this view
```

**Two levels of permissions:**
- `has_permission` — checked before the view runs (e.g., is the user authenticated and is their role correct?)
- `has_object_permission` — checked when `self.check_object_permissions(request, obj)` is called inside the view (e.g., does this user own this specific record?)

---

## 5. Inventory: Signals for Automation

Signals are Django's event system. Here they auto-create `BranchInventory` records.

```python
# When a new Branch is created → create stock entries for every existing menu item
@receiver(post_save, sender=Branch)
def create_inventory_for_new_branch(sender, instance, created, **kwargs):
    if not created:
        return
    items = MenuItem.objects.filter(is_active=True)
    BranchInventory.objects.bulk_create([
        BranchInventory(menu_item=item, branch=instance, current_stock=0)
        for item in items
    ], ignore_conflicts=True)

# When a new MenuItem is created → create stock entries for every branch
@receiver(post_save, sender=MenuItem)
def create_inventory_for_new_item(sender, instance, created, **kwargs):
    if not created:
        return
    branches = Branch.objects.filter(is_active=True)
    BranchInventory.objects.bulk_create([...], ignore_conflicts=True)
```

The `BranchInventory` model has a smart `effective_price` property — branches can override the base price, but fall back to it if not:
```python
@property
def effective_price(self):
    return self.price_override if self.price_override is not None else self.menu_item.base_price
```

### `StockLog` — Immutable Ledger Pattern
Every stock movement (sale, restock, waste, transfer) is recorded as an **immutable row**. The `current_stock` on `BranchInventory` is kept in sync atomically. This gives full stock history and supports audits.

```python
class StockLog(models.Model):
    class Action(models.TextChoices):
        RESTOCK, SALE, WASTE, ADJUST, TRANSFER_IN, TRANSFER_OUT = ...
    
    quantity     = models.DecimalField(...)
    before_stock = models.DecimalField(...)   # snapshot before
    after_stock  = models.DecimalField(...)   # snapshot after
    # Never edited or deleted after creation
```

---

## 6. Billing: Snapshot Pattern

A common mistake in billing systems: linking sale items to live product records. If the product price changes later, historical bills look wrong.

This project solves it with **snapshot fields** on `SaleItem`:
```python
class SaleItem(models.Model):
    sale       = models.ForeignKey(Sale, ...)
    menu_item  = models.ForeignKey(MenuItem, on_delete=models.PROTECT)  # reference kept

    # ↓ These are FROZEN at billing time — never change even if MenuItem is edited
    item_name   = models.CharField(...)
    unit_price  = models.DecimalField(...)
    tax_percent = models.DecimalField(...)
    line_total  = models.DecimalField(...)
```

Similarly, `Sale` financials (subtotal, tax, total) are frozen at creation. Comments in the model say: *"frozen at billing time, NEVER recalculated"* — a clear intentional design decision.

### Payment Methods
Support for split payments (paying part by cash, part by UPI, etc.):
```python
class PaymentMethod(models.TextChoices):
    CASH, CARD, UPI, CREDIT, SPLIT = ...

class Payment(models.Model):
    sale   = ForeignKey(Sale, related_name='payments')  # one Sale, many Payments
    method = CharField(...)
    amount = DecimalField(...)
```

---

## 7. Members: The Ledger Pattern

Instead of storing a `balance` field (which can get out of sync), the balance is always *computed* from a `CreditLedger` table:

```python
class Member(models.Model):
    credit_limit = models.DecimalField(...)
    # NO balance field!

    @property
    def balance(self):
        result = self.ledger_entries.aggregate(total=Sum('amount'))
        return result['total'] or 0

    @property
    def available_credit(self):
        return max(self.credit_limit - self.balance, 0)

class CreditLedger(models.Model):
    member     = ForeignKey(Member, related_name='ledger_entries')
    amount     = DecimalField(...)   # positive = credit, negative = debit
    entry_type = CharField(choices=[CREDIT, DEBIT, REVERSAL, REFUND])
    # Never edited or deleted
```

**Why this is better than a balance field:**
- Concurrent updates can cause race conditions on a balance field
- The ledger is the source of truth — perfect audit trail
- Reversals and refunds are just new entries, never retroactive edits

---

## 8. Attendance: Complex Domain Modelling

The attendance module shows how to model real-world complexity:

```
Shift           → named time slot (Morning 9am–5pm)
ShiftAssignment → which staff member works which shift, for which date range
AttendancePolicy → per-branch rules (grace periods, overtime threshold)
AttendanceRecord → one row per staff per date (check_in, check_out, status)
BreakLog        → multiple breaks per shift (meal, prayer, etc.)
MonthlyAttendanceSummary → pre-aggregated monthly stats (rebuilt periodically)
```

Notable design decisions:
- `AttendanceRecord` has `unique_together = ('user', 'branch', 'date')` — one record per person per day
- Corrections use a self-referential FK (`original_record`) and `status=CORRECTED`, rather than editing or deleting history
- Face recognition attendance: `face_encoding = models.JSONField(null=True)` on User stores 128 float values
- `check_in_confidence` / `check_out_confidence` floats track face-recognition match quality

---

## 9. Admin Panel: Audit Logging

Every admin action (user creation, password reset, branch toggle) is recorded:

```python
class AdminAuditLog(models.Model):
    performed_by  = ForeignKey(User, ...)    # who did it
    action_type   = CharField(choices=ActionType.choices)
    target_user   = ForeignKey(User, ...)    # who was affected
    target_branch = ForeignKey(Branch, ...)  # which branch was affected
    metadata      = models.JSONField(...)    # flexible extra data (old_role, new_role, etc.)
    ip_address    = models.GenericIPAddressField(...)
    created_at    = models.DateTimeField(auto_now_add=True)
```

A helper function centralises log creation:
```python
def log_action(performed_by, action_type, description, target_user=None, ...):
    AdminAuditLog.objects.create(...)

# Used in every admin view:
log_action(
    performed_by = request.user,
    action_type  = AdminAuditLog.ActionType.USER_CREATED,
    description  = f"Created user {user.email}",
    metadata     = {'role': user.role},
    request      = request,
)
```

---

## 10. Analytics Service

The `AnalyticsService` class demonstrates clean, reusable query patterns:

### ORM Aggregations
```python
# Count, Sum, Avg in one query
report = Sale.objects.filter(status='PAID').values('billed_by__full_name') \
    .annotate(
        bill_count = Count('id'),
        revenue    = Sum('total'),
        avg_bill   = Avg('total'),
    ).order_by('-revenue')

# TruncDate groups by calendar day
daily = Sale.objects.annotate(day=TruncDate('created_at')) \
    .values('day').annotate(revenue=Sum('total'))
```

### Gap-filling for Charts
Raw SQL/ORM only returns days with data. For a chart, you need every day:
```python
daily_map = {str(row['day']): row for row in daily_qs}

result = []
for i in range(days):
    day_str = str(start_date + timedelta(days=i))
    if day_str in daily_map:
        result.append({...actual data...})
    else:
        result.append({'date': day_str, 'revenue': '0', 'bills': 0})  # zero fill
```

---

## 11. Settings Split (base / development / production)

```python
# config/settings/base.py     — shared across all environments
# config/settings/development.py  — DEBUG=True, looser settings
# config/settings/production.py   — DEBUG=False, strict settings

# base.py uses python-decouple for environment variables:
from decouple import config
SECRET_KEY = config('SECRET_KEY', default='change-me-in-production')
DB_NAME    = config('DB_NAME', default='restaurant_os')
```

**`python-decouple`** reads from a `.env` file or environment variables, keeping secrets out of code.

Time zone is set to `'Asia/Kolkata'` — important for a restaurant system where billing timestamps need to be in local time.

---

## 12. Receipt Service (Thermal Printer)

A clean utility class that builds 42-character-wide text receipts for thermal printers:

```python
class ReceiptService:
    @staticmethod
    def build_receipt_lines(sale_data: dict) -> list[str]:
        W = 42  # 80mm thermal printer width

        def row(left, right):
            space = W - len(left) - len(right)
            return left + (' ' * max(space, 1)) + right

        # e.g. "Bill No:             BILL-20241201-A3F2"
```

Two modes:
- `preview_receipt()` → returns a plain-text string (used in the API for preview)
- `print_receipt()` → sends to an actual printer via `python-escpos` (USB/Network/Serial), gracefully skips if library not installed

---

## 13. Key Django Concepts Practised

| Concept | Where Used |
|---|---|
| `AbstractBaseUser` + custom manager | `accounts/models.py` |
| `TextChoices` for enum fields | Roles, Status, PaymentMethod, etc. |
| `ForeignKey` with `related_name` | Throughout — `sale.items.all()`, `member.ledger_entries.all()` |
| `auto_now_add` / `auto_now` | `created_at`, `updated_at` on every model |
| `JSONField` | `face_encoding`, `metadata`, `tags` |
| `unique_together` | `BranchInventory(menu_item, branch)`, `AttendanceRecord(user, branch, date)` |
| `@property` | `effective_price`, `balance`, `available_credit`, `is_low_stock` |
| Django Signals | Auto-create inventory on new Branch/MenuItem |
| `bulk_create` | Efficient batch inserts in signals |
| `select_related` | Avoid N+1 queries: `Sale.objects.select_related('branch', 'billed_by')` |
| `update_fields` | Efficient partial saves: `user.save(update_fields=['is_active'])` |
| Model `Meta.indexes` | Performance indexes on frequently-filtered fields |
| Custom exception handler | `apps.accounts.exceptions.custom_exception_handler` in DRF settings |
| `PROTECT` on ForeignKey | Prevent accidental deletion of linked data (e.g. billing records) |

---

## 14. Things to Learn Next (based on this project)

- **`select_for_update()`** — atomic stock deduction to prevent race conditions when two sales happen simultaneously
- **`django-filter`** — cleaner query param filtering than manual `if branch_id: qs.filter(...)` chains
- **Celery + Redis** — for background tasks like rebuilding `MonthlyAttendanceSummary`
- **`pytest-django`** — the test files exist but are mostly empty; write real tests
- **`drf-spectacular`** — auto-generate OpenAPI/Swagger docs from your DRF views
- **Database transactions** — `transaction.atomic()` to ensure sale creation + stock deduction happen atomically

---

*Notes generated from source code at: https://github.com/joyaljosepaulm05-debug/restaurantos*
