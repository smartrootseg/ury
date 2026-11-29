"""Use ERPNext's loyalty ledger and POS Invoice submission at URY checkout."""

import frappe
from frappe import _
from frappe.utils import cint, flt, today
from erpnext.accounts.doctype.loyalty_program.loyalty_program import get_loyalty_details


def checkout_rewards(doc):
    program = frappe.db.get_value("Customer", doc.customer, "loyalty_program")
    if not program or doc.is_return:
        return None
    settings = frappe.db.get_value(
        "Loyalty Program", program, ["company", "conversion_factor"], as_dict=True
    )
    if not settings or settings.company != doc.company or not settings.conversion_factor:
        return None
    balance = get_loyalty_details(doc.customer, program, company=doc.company)
    return {
        "program": program,
        "available": max(0, cint(balance["loyalty_points"])),
        "unit_value": settings.conversion_factor / (doc.conversion_rate or 1),
        "selected": cint(doc.loyalty_points) if doc.redeem_loyalty_points else 0,
    }


@frappe.whitelist()
def get_checkout_rewards(invoice):
    from ury.ury.doctype.ury_order.ury_order import _enforce_order_access
    from ury.ury_pos.api import getBranch

    doc = frappe.get_doc("POS Invoice", invoice)
    doc.check_permission("read")
    branch = getBranch()
    if branch and doc.branch and branch != doc.branch:
        frappe.throw(_("This order belongs to another branch."), frappe.PermissionError)
    _enforce_order_access(doc)
    if doc.docstatus == 0:
        return checkout_rewards(doc)


def apply_checkout_points(doc, points):
    if type(points) is not int and not (isinstance(points, str) and points.isascii() and points.isdigit()):
        frappe.throw(_("Enter a whole number of loyalty points."))
    points = int(points)
    if points < 0:
        frappe.throw(_("Enter a positive number of loyalty points."))
    doc.redeem_loyalty_points = int(bool(points))
    doc.loyalty_points = points
    doc.loyalty_amount = 0
    if not points:
        return
    reward = checkout_rewards(doc)
    if not reward or points > reward["available"]:
        frappe.throw(_("The customer has insufficient loyalty points."))
    doc.loyalty_program = reward["program"]
    doc.validate_loyalty_transaction()
    bill = doc.grand_total if doc.is_rounded_total_disabled() else doc.rounded_total
    if flt(doc.loyalty_amount / (doc.conversion_rate or 1), doc.precision("grand_total")) > bill:
        frappe.throw(_("The value of the points exceeds the invoice total."))


def lock_redemption_balance(doc):
    # A printed draft has not spent its points yet. Read the current ledger
    # under a lock at final submission, including when another till just paid.
    entry = frappe.qb.DocType("Loyalty Point Entry")
    day = today()
    rows = (frappe.qb.from_(entry).select(entry.loyalty_points)
            .where((entry.customer == doc.customer) & (entry.company == doc.company)
                   & (entry.loyalty_program == doc.loyalty_program)
                   & (entry.posting_date <= day) & (entry.expiry_date >= day))
            .orderby(entry.name).for_update().run())
    if sum(row[0] for row in rows) < doc.loyalty_points:
        frappe.throw(_("The customer's loyalty balance changed. Reopen payment to refresh it."))
