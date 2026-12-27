"""Aura Skincare customer support policies (source of truth for the agent)."""

POLICIES = {
    "shipping": (
        "Free shipping on orders of ₹499 and above; ₹50 shipping fee on orders below ₹499. "
        "Delivery takes 3-5 business days."
    ),
    "returns": (
        "Returns are accepted within 7 days of delivery, only for unopened, unused items "
        "in their original packaging."
    ),
    "damaged_defective": (
        "Damaged or defective items must be reported within 48 hours of delivery, with photos, "
        "to receive a replacement."
    ),
    "cancellation": (
        "Orders can be cancelled ONLY while they are in Processing. Once an order is Shipped or "
        "Out for Delivery it cannot be cancelled (the customer may refuse the package at the door)."
    ),
    "cod": "Cash on Delivery is available for orders up to ₹2,500 (pay by Cash or UPI at the door).",
    "discounts": (
        "Mention a discount or offer ONLY if one has been added by the manager in Custom Instructions."
    ),
    "skin_health": (
        "Never give medical advice on skin or health questions; suggest the customer speak to a doctor."
    ),
}

# Numeric values for rule checks in code.
FREE_SHIPPING_THRESHOLD = 499
SHIPPING_FEE_BELOW_THRESHOLD = 50
DELIVERY_DAYS = (3, 5)
RETURN_WINDOW_DAYS = 7
DAMAGE_REPORT_WINDOW_HOURS = 48
COD_MAX_ORDER_VALUE = 2500
CANCELLABLE_STATUSES = {"Processing"}


def policies_as_text() -> str:
    """Render all policies as a bulleted block for prompts."""
    return "\n".join(f"- {k.replace('_', ' ').title()}: {v}" for k, v in POLICIES.items())
