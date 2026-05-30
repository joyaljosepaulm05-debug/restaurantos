from django.db import models
from django.db.models import Sum
import uuid


def generate_card_number():
    return 'MEM-' + uuid.uuid4().hex[:8].upper()


class Member(models.Model):

    class Tier(models.TextChoices):
        STANDARD = 'STANDARD', 'Standard'
        SILVER   = 'SILVER',   'Silver'
        GOLD     = 'GOLD',     'Gold'
        PLATINUM = 'PLATINUM', 'Platinum'

    card_number  = models.CharField(max_length=20, unique=True,
                                    default=generate_card_number, db_index=True)
    full_name    = models.CharField(max_length=150)
    phone        = models.CharField(max_length=15, unique=True, db_index=True)
    email        = models.EmailField(blank=True)
    tier         = models.CharField(max_length=10, choices=Tier.choices,
                                    default=Tier.STANDARD)
    credit_limit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_active    = models.BooleanField(default=True)
    joined_at    = models.DateTimeField(auto_now_add=True)

    # NO balance field — always computed from CreditLedger via SUM
    # This is the ledger pattern: the ledger IS the truth

    def __str__(self):
        return f"{self.card_number} — {self.full_name}"

    @property
    def balance(self):
        """
        Current balance = SUM of all ledger entries.
        Positive entries = credits (top-ups, refunds).
        Negative entries = debits (payments against bills).
        """
        result = self.ledger_entries.aggregate(total=Sum('amount'))
        return result['total'] or 0

    @property
    def available_credit(self):
        """How much more the member can spend on credit."""
        return max(self.credit_limit - self.balance, 0)

    class Meta:
        ordering = ['full_name']


class CreditLedger(models.Model):
    """
    Append-only ledger — every top-up and debit is a row here.
    NEVER edited or deleted after creation.
    Balance is always derived by summing all rows for a member.
    """

    class EntryType(models.TextChoices):
        CREDIT   = 'CREDIT',   'Credit (Top-up)'
        DEBIT    = 'DEBIT',    'Debit (Payment)'
        REVERSAL = 'REVERSAL', 'Reversal'
        REFUND   = 'REFUND',   'Refund'

    member      = models.ForeignKey(Member, on_delete=models.PROTECT,
                                    related_name='ledger_entries')
    sale        = models.ForeignKey('billing.Sale', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='credit_entries')
    amount      = models.DecimalField(max_digits=12, decimal_places=2)
    # Positive = money added to account (CREDIT, REFUND)
    # Negative = money spent      (DEBIT, REVERSAL)

    entry_type  = models.CharField(max_length=10, choices=EntryType.choices)
    description = models.CharField(max_length=255, blank=True)
    created_by  = models.ForeignKey('accounts.User', on_delete=models.PROTECT)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['member', '-created_at']),
        ]

    def __str__(self):
        sign = '+' if self.amount >= 0 else ''
        return f"{self.entry_type} {sign}₹{self.amount} — {self.member.card_number}"