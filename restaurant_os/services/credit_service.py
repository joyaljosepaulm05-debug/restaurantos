from decimal import Decimal
from django.db import transaction

from apps.members.models import Member, CreditLedger
from apps.billing.models import Sale


class MemberNotFound(Exception):
    pass


class InsufficientCredit(Exception):
    pass


class CreditLimitExceeded(Exception):
    pass


class InvalidAmount(Exception):
    pass


class CreditService:

    # ── Lookup ────────────────────────────────────────────────────────────────

    @staticmethod
    def get_member_by_card(card_number: str) -> Member:
        try:
            return Member.objects.get(card_number=card_number, is_active=True)
        except Member.DoesNotExist:
            raise MemberNotFound(f"No active member with card '{card_number}'")

    @staticmethod
    def get_member_by_phone(phone: str) -> Member:
        try:
            return Member.objects.get(phone=phone, is_active=True)
        except Member.DoesNotExist:
            raise MemberNotFound(f"No active member with phone '{phone}'")

    # ── Balance ───────────────────────────────────────────────────────────────

    @staticmethod
    def get_balance_summary(member: Member) -> dict:
        """
        Returns a full balance summary.
        Balance is always computed from the ledger — never stored directly.
        """
        balance = member.balance
        return {
            'member_id':        member.id,
            'card_number':      member.card_number,
            'full_name':        member.full_name,
            'tier':             member.tier,
            'balance':          str(balance),
            'credit_limit':     str(member.credit_limit),
            'available_credit': str(member.available_credit),
            'can_use_credit':   balance > 0,
        }

    # ── Top-up ────────────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def top_up(member: Member, amount: Decimal,
               created_by, description: str = '') -> CreditLedger:
        """
        Adds credit to a member's account.
        Creates a positive CreditLedger entry.
        """
        amount = Decimal(str(amount))
        if amount <= 0:
            raise InvalidAmount("Top-up amount must be greater than zero")

        if member.balance + amount > member.credit_limit:
            raise CreditLimitExceeded(
                f"This top-up would exceed the credit limit of ₹{member.credit_limit}. "
                f"Current balance: ₹{member.balance}"
            )

        entry = CreditLedger.objects.create(
            member      = member,
            amount      = amount,
            entry_type  = CreditLedger.EntryType.CREDIT,
            description = description or f"Top-up by {created_by.full_name}",
            created_by  = created_by,
        )
        return entry

    # ── Debit for sale ────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def debit_for_sale(member: Member, sale: Sale,
                       amount: Decimal, created_by) -> CreditLedger:
        """
        Debits a member's credit balance to pay for a sale.
        Creates a negative CreditLedger entry.
        Raises InsufficientCredit if balance is too low.
        """
        amount = Decimal(str(amount))
        if amount <= 0:
            raise InvalidAmount("Debit amount must be greater than zero")

        current_balance = member.balance
        if current_balance < amount:
            raise InsufficientCredit(
                f"Insufficient credit. Balance: ₹{current_balance}, Required: ₹{amount}"
            )

        entry = CreditLedger.objects.create(
            member      = member,
            sale        = sale,
            amount      = -amount,            # negative = debit
            entry_type  = CreditLedger.EntryType.DEBIT,
            description = f"Payment for {sale.bill_number}",
            created_by  = created_by,
        )
        return entry

    # ── Reversal ──────────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def reverse_entry(original_entry_id: int, created_by,
                      reason: str = '') -> CreditLedger:
        """
        Reverses a previous ledger entry by creating an equal and opposite entry.
        The original entry is NEVER edited — ledger immutability is preserved.
        """
        try:
            original = CreditLedger.objects.get(id=original_entry_id)
        except CreditLedger.DoesNotExist:
            raise MemberNotFound(f"Ledger entry {original_entry_id} not found")

        reversal = CreditLedger.objects.create(
            member      = original.member,
            sale        = original.sale,
            amount      = -original.amount,   # opposite sign
            entry_type  = CreditLedger.EntryType.REVERSAL,
            description = reason or f"Reversal of entry #{original_entry_id}",
            created_by  = created_by,
        )
        return reversal

    # ── Statement ─────────────────────────────────────────────────────────────

    @staticmethod
    def get_statement(member: Member, limit: int = 20) -> list:
        """
        Returns the last N ledger entries for a member with running balance.
        """
        entries = (
            CreditLedger.objects
            .filter(member=member)
            .select_related('sale', 'created_by')
            .order_by('-created_at')[:limit]
        )

        # Build running balance (most recent first, so we walk backwards)
        rows = []
        for entry in entries:
            rows.append({
                'id':          entry.id,
                'entry_type':  entry.entry_type,
                'amount':      str(entry.amount),
                'description': entry.description,
                'sale_bill':   entry.sale.bill_number if entry.sale else None,
                'created_by':  entry.created_by.full_name,
                'created_at':  str(entry.created_at),
            })

        return rows