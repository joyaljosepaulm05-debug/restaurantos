from decimal import Decimal


class ReceiptService:

    @staticmethod
    def build_receipt_lines(sale_data: dict) -> list[str]:
        """
        Builds a list of plain-text lines for a thermal printer receipt.
        sale_data is the dict produced by SaleSerializer.
        """
        W = 42  # character width of a typical 80mm thermal printer

        def divider(char='-'):
            return char * W

        def center(text):
            return text.center(W)

        def row(left, right):
            space = W - len(left) - len(right)
            return left + (' ' * max(space, 1)) + right

        lines = []

        branch_name = sale_data.get('branch_name', 'Restaurant')
        lines.append(center('=' * W))
        lines.append(center(branch_name.upper()))
        lines.append(center('TAX INVOICE'))
        lines.append(divider())
        lines.append(row('Bill No:', sale_data.get('bill_number', '')))
        lines.append(row('Date:',    sale_data.get('created_at', '')[:10]))
        lines.append(row('Cashier:', sale_data.get('billed_by_name', '')))
        if sale_data.get('member_card'):
            lines.append(row('Member:', sale_data['member_card']))
        lines.append(divider())

        # Items
        lines.append(row('Item', 'Amount'))
        lines.append(divider())

        for item in sale_data.get('items', []):
            name      = item['item_name'][:22]
            qty       = Decimal(str(item['quantity']))
            price     = Decimal(str(item['unit_price']))
            total     = Decimal(str(item['line_total']))
            tax_pct   = Decimal(str(item['tax_percent']))

            lines.append(name)
            detail = f"  {qty} x ₹{price}"
            if tax_pct > 0:
                detail += f" (Tax {tax_pct}%)"
            lines.append(row(detail, f'₹{total:.2f}'))

        lines.append(divider())

        # Totals
        lines.append(row('Subtotal:', f"₹{Decimal(str(sale_data['subtotal'])):.2f}"))
        lines.append(row('Tax:',      f"₹{Decimal(str(sale_data['tax_total'])):.2f}"))

        if Decimal(str(sale_data.get('discount_amount', '0'))) > 0:
            lines.append(row('Discount:', f"-₹{Decimal(str(sale_data['discount_amount'])):.2f}"))

        lines.append(divider('='))
        lines.append(row('TOTAL:', f"₹{Decimal(str(sale_data['total'])):.2f}"))
        lines.append(divider('='))

        # Payments
        for payment in sale_data.get('payments', []):
            lines.append(row(
                f"  {payment['method']}:",
                f"₹{Decimal(str(payment['amount'])):.2f}"
            ))

        lines.append(divider())
        lines.append(center('Thank you for visiting!'))
        lines.append(center('Please visit again'))
        lines.append(divider('='))

        return lines

    @staticmethod
    def preview_receipt(sale_data: dict) -> str:
        """Returns receipt as a single string — used for API preview."""
        return '\n'.join(ReceiptService.build_receipt_lines(sale_data))

    @staticmethod
    def print_receipt(sale_data: dict, connection_type: str = 'usb', **kwargs):
        """
        Sends receipt to a thermal printer via python-escpos.
        connection_type: 'usb' | 'network' | 'serial'

        This requires python-escpos to be installed:
            pip install python-escpos

        Skips gracefully if the library is not installed
        or no printer is connected (dev environment).
        """
        try:
            from escpos.printer import Usb, Network, Serial
        except ImportError:
            print("[ReceiptService] python-escpos not installed — skipping print")
            return

        lines = ReceiptService.build_receipt_lines(sale_data)

        try:
            if connection_type == 'network':
                p = Network(kwargs.get('host', '192.168.1.100'), kwargs.get('port', 9100))
            elif connection_type == 'serial':
                p = Serial(kwargs.get('devfile', '/dev/ttyUSB0'))
            else:
                p = Usb(kwargs.get('vendor_id', 0x04b8), kwargs.get('product_id', 0x0202))

            for line in lines:
                p.text(line + '\n')
            p.cut()

        except Exception as e:
            print(f"[ReceiptService] Print failed: {e}")