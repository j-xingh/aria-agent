"""Aura Skincare's data and rules. Plain Python: no AI in this file."""
import re

import store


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


WORDS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))


TEENS = dict(zip("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), map(str, range(10, 20))))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), "23456789"))


def digits(text):
    """Any spoken or typed number to digits: 'double two four', 'eleven seventy seven'."""
    out, repeat, tens = "", 1, ""
    for part in re.findall(r"[a-z]+|\d", text.lower()) + ["end"]:
        number = "0" if part == "oh" else WORDS.get(part) or TEENS.get(part) or (part if part.isdigit() else None)
        if tens:  # 'seventy seven' is 77, 'seventy' alone is 70
            if number and len(number) == 1 and number != "0":
                out, tens = out + tens + number, ""
                continue
            out, tens = out + tens + "0", ""
        if part in ("double", "triple"):
            repeat = 2 if part == "double" else 3
        elif part in TENS:
            tens = TENS[part]
        elif number:
            out, repeat = out + number * repeat, 1
    return out


def clean_id(text):
    """Turns 'ord 103' or '103' into 'ORD-103'."""
    return "ORD-" + digits(text)


def status(order_id):
    return "Cancelled" if order_id in store.cancelled() else ORDERS[order_id]["status"]


def get_order(order_id, last4, verified):
    order_id = clean_id(order_id)
    order = ORDERS.get(order_id)
    if not order or order["phone"] != digits(last4):
        return "Not verified: order ID and phone digits do not match. Ask again."
    verified.add(order_id)  # remember for the rest of this call
    details = {k: v for k, v in order.items() if k != "phone"}
    details["status"] = status(order_id)
    return f"{order_id}: {details}"


def cancel(order_id, verified):
    order_id = clean_id(order_id)
    if order_id not in verified:
        return "Refused: caller is not verified for this order."
    if status(order_id) != "Processing":
        return f"Refused: order is {status(order_id)}, so it cannot be cancelled."
    store.mark_cancelled(order_id)
    return f"{order_id} is now Cancelled."