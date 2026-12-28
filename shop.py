"""Aura Skincare's data and rules. Plain Python: no AI in this file."""
import re


def _order(name, phone, item, value, payment, status, note):
    return dict(name=name, phone=phone, item=item, value=value,
                payment=payment, status=status, note=note)


ORDERS = {
    "ORD-101": _order("Priya Sharma", "4321", "Vitamin C Serum (30ml)", 699, "Prepaid", "Out for Delivery", "BlueDart BD-982103. Expected by 6 PM today."),
    "ORD-102": _order("Rahul Verma", "8890", "Hydrating Sunscreen SPF 50", 499, "Prepaid", "Delivered", "Delhivery DL-441029. Delivered 14 days ago."),
    "ORD-103": _order("Ananya Patel", "1177", "Green Tea Face Wash + Toner", 850, "COD", "Processing", "Ordered 3 hours ago."),
    "ORD-104": _order("Karan Mehta", "5602", "Night Repair Cream", 1250, "Prepaid", "Delivered", "BlueDart BD-982377. Delivered 3 days ago."),
    "ORD-105": _order("Sneha Iyer", "7345", "Skincare Gift Box", 2799, "Prepaid", "Shipped", "Delhivery DL-441506. Expected in 2 days."),
    "ORD-106": _order("Imran Khan", "2468", "Rose Toner (glass bottle)", 450, "COD", "Delivered", "BlueDart BD-982410. Delivered yesterday."),
}


def clean_id(text):
    """Turns 'ord 103' or '103' into 'ORD-103'."""
    return "ORD-" + re.sub(r"\D", "", text)


def get_order(order_id, last4, verified):
    order_id = clean_id(order_id)
    order = ORDERS.get(order_id)
    if not order or order["phone"] != re.sub(r"\D", "", last4):
        return "Not verified: order ID and phone digits do not match. Ask again."
    verified.add(order_id)  # remember for the rest of this call
    details = {k: v for k, v in order.items() if k != "phone"}
    return f"{order_id}: {details}"


def cancel(order_id, verified):
    order_id = clean_id(order_id)
    if order_id not in verified:
        return "Refused: caller is not verified for this order."
    order = ORDERS[order_id]
    if order["status"] != "Processing":
        return f"Refused: order is {order['status']}, so it cannot be cancelled."
    order["status"] = "Cancelled"
    return f"{order_id} is now Cancelled."