import frappe
from frappe.utils import cint

from ury.ury.utils.department_scope import get_user_branches

TABLE_OCCUPANCY_EVENT = "ury_table_occupancy_updated"
TABLE_OCCUPANCY_FIELDS = [
	"name",
	"occupied",
	"latest_invoice_time",
	"restaurant",
	"restaurant_room",
	"branch",
	"disabled",
]


def publish_table_occupancy_update(table):
	if not table:
		return

	row = frappe.db.get_value("URY Table", table, TABLE_OCCUPANCY_FIELDS, as_dict=True)
	if not row:
		return

	payload = dict(row)
	payload["occupied"] = cint(payload.get("occupied"))
	payload["disabled"] = cint(payload.get("disabled"))
	if payload.get("latest_invoice_time") is not None:
		payload["latest_invoice_time"] = str(payload["latest_invoice_time"])

	branch = payload.get("branch")
	if not branch:
		return

	assigned_users = frappe.get_all(
		"URY User",
		filters={"parent": branch, "parenttype": "Branch", "parentfield": "user"},
		pluck="user",
		distinct=True,
	)
	if not assigned_users:
		return

	users = frappe.get_all(
		"User",
		filters={"name": ["in", assigned_users], "enabled": 1},
		pluck="name",
	)
	table_doc = frappe.get_doc("URY Table", table)
	for user in users:
		if (
			user != "Guest"
			and branch in get_user_branches(user)
			and frappe.has_permission("URY Table", "read", doc=table_doc, user=user)
		):
			frappe.publish_realtime(TABLE_OCCUPANCY_EVENT, payload, user=user, after_commit=True)


def publish_table_occupancy_updates(tables):
	for table in dict.fromkeys(table for table in tables if table):
		publish_table_occupancy_update(table)
