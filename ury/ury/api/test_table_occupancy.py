from unittest.mock import call, patch

from frappe.tests import IntegrationTestCase

from ury.ury.api.table_occupancy import (
	TABLE_OCCUPANCY_EVENT,
	publish_table_occupancy_update,
	publish_table_occupancy_updates,
)


class TestTableOccupancy(IntegrationTestCase):
	@patch("ury.ury.api.table_occupancy.frappe.publish_realtime")
	@patch("ury.ury.api.table_occupancy.frappe.db.get_value")
	@patch("ury.ury.api.table_occupancy.frappe.get_all")
	@patch("ury.ury.api.table_occupancy.frappe.get_doc")
	@patch("ury.ury.api.table_occupancy.frappe.has_permission")
	@patch("ury.ury.api.table_occupancy.get_user_branches")
	def test_publishes_after_commit_only_to_authorized_users(
		self, get_branches, has_permission, get_doc, get_all, get_value, publish
	):
		get_value.return_value = {
			"name": "T1",
			"occupied": 1,
			"latest_invoice_time": "11:32:10.269023",
			"restaurant": "URY",
			"restaurant_room": "Ground Floor",
			"branch": "URY",
			"disabled": 0,
		}

		assigned = ["allowed@example.com", "other-branch@example.com", "no-read@example.com", "disabled@example.com"]
		get_all.side_effect = [assigned, assigned[:-1]]
		get_branches.side_effect = lambda user: ["Another Branch"] if user == "other-branch@example.com" else ["URY"]
		has_permission.side_effect = lambda *args, user, **kwargs: user == "allowed@example.com"

		publish_table_occupancy_update("T1")

		publish.assert_called_once_with(
			TABLE_OCCUPANCY_EVENT,
			get_value.return_value,
			user="allowed@example.com",
			after_commit=True,
		)
		self.assertEqual(get_all.call_args_list, [
			call("URY User", filters={"parent": "URY", "parenttype": "Branch", "parentfield": "user"}, pluck="user", distinct=True),
			call("User", filters={"name": ["in", assigned], "enabled": 1}, pluck="name"),
		])
		get_doc.assert_called_once_with("URY Table", "T1")

	@patch("ury.ury.api.table_occupancy.frappe.publish_realtime")
	@patch("ury.ury.api.table_occupancy.frappe.db.get_value")
	def test_missing_or_empty_tables_do_not_publish(self, get_value, publish):
		publish_table_occupancy_update(None)
		get_value.return_value = None
		publish_table_occupancy_update("Missing")

		get_value.assert_called_once()
		publish.assert_not_called()

	@patch("ury.ury.api.table_occupancy.frappe.publish_realtime")
	@patch("ury.ury.api.table_occupancy.frappe.db.get_value")
	def test_bulk_publish_deduplicates_and_preserves_order(self, get_value, publish):
		get_value.side_effect = [{"name": "T2"}, {"name": "T1"}]

		publish_table_occupancy_updates(["T2", "T1", "T2", None])

		self.assertEqual(
			get_value.call_args_list,
			[
				call(
					"URY Table",
					"T2",
					[
						"name",
						"occupied",
						"latest_invoice_time",
						"restaurant",
						"restaurant_room",
						"branch",
						"disabled",
					],
					as_dict=True,
				),
				call(
					"URY Table",
					"T1",
					[
						"name",
						"occupied",
						"latest_invoice_time",
						"restaurant",
						"restaurant_room",
						"branch",
						"disabled",
					],
					as_dict=True,
				),
			],
		)
		publish.assert_not_called()  # No branch: never fall back to the site-wide room.
