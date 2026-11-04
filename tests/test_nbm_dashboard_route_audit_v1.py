import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "research"))
from audit_nbm_dashboard_route_v1 import (
    dashboard_script_url,
    date_selector_contract,
    displayed_reference,
    selector_page,
    temperature_cycle_pages,
)


class DashboardRouteAuditTests(unittest.TestCase):
    def test_finds_single_selector_script_and_resolves_host_relative_route(self):
        html = '<script src="./src/shared/js/javascript_dash.js"></script>'
        self.assertEqual(
            dashboard_script_url(html),
            "https://blend.mdl.nws.noaa.gov/src/shared/js/javascript_dash.js",
        )

    def test_cycle_hour_selector_is_not_date_specific(self):
        self.assertEqual(selector_page("12z"), "Max_Temperature_12.html")
        with self.assertRaises(ValueError):
            selector_page("2026110312z")

    def test_selector_is_rolling_24_hours_with_date_label_and_hour_id(self):
        source = """function getDateTime() {
while ( looptime < 24 ) {
var day = utc.toLocaleDateString('en-us');
var hour = String(utc.getHours()).padStart(2, '0');
`${startHTML}${datetime}${leftHTML}${hour}${newLeft}${hour}`;
}
function getAvailableProjectionCount() { }
"""
        self.assertEqual(date_selector_contract(source)["hours_in_selector"], 24)
        with self.assertRaises(ValueError):
            date_selector_contract(source.replace("while ( looptime < 24 )", "while ( looptime < 48 )"))

    def test_inventory_requires_all_24_cycle_hour_pages(self):
        links = [f"Max_Temperature_{hour:02d}.html" for hour in range(24)]
        links += ["Max_Temperature_2026110312.html", "Other.html"]
        self.assertEqual(temperature_cycle_pages(links), [f"Max_Temperature_{hour:02d}.html" for hour in range(24)])

    def test_reference_parser_binds_version_and_time(self):
        self.assertEqual(
            displayed_reference("<h1>NBM v5.0 - Reference Time 2026-11-02 12:00 UTC</h1>"),
            ("5.0", "2026-11-02 12:00 UTC"),
        )
        self.assertEqual(displayed_reference("no run metadata"), (None, None))


if __name__ == "__main__":
    unittest.main()
