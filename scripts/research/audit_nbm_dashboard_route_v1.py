"""Audit the public MDL NBM dashboard route used for contributor pages."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen

EXPERIMENT_ID = "nbm_post_rrfs_transition_source_feasibility_v1"
DASHBOARD_URL = "https://blend.mdl.nws.noaa.gov/nbm-dashboard"
HTML_ROOT_URL = "https://blend.mdl.nws.noaa.gov/nbm/html/."
TEMPERATURE_PAGE_URL = "https://blend.mdl.nws.noaa.gov/nbm/html/Max_Temperature_12.html"
TARGET_CYCLE = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def request_page(url: str) -> dict:
    started = utc_now()
    request = Request(url, headers={"User-Agent": "weather-markets-source-audit/1.0"})
    with urlopen(request, timeout=30) as response:
        body = response.read()
        result = {
            "url": url,
            "request_started_utc": started,
            "response_completed_utc": utc_now(),
            "http_status": response.status,
            "response_bytes": len(body),
            "response_sha256": hashlib.sha256(body).hexdigest(),
            "content_type": response.headers.get("Content-Type", ""),
            "body": body,
        }
    return result


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.links.append(str(values["href"]))
        elif tag == "script" and values.get("src"):
            self.scripts.append(str(values["src"]))


def dashboard_script_url(html: str) -> str:
    parser = LinkParser()
    parser.feed(html)
    matches = [src for src in parser.scripts if src.endswith("javascript_dash.js")]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one dashboard selector script, found {len(matches)}")
    return urljoin(DASHBOARD_URL, matches[0])


def selector_page(cycle_id: str) -> str:
    """Reproduce the dashboard's cycle-hour-only selected table filename."""
    if not re.fullmatch(r"(?:0[0-9]|1[0-9]|2[0-3])z", cycle_id):
        raise ValueError("cycle id must be an hourly UTC selector such as 12z")
    hour = cycle_id[:-1]
    return f"Max_Temperature_{hour}.html"


def temperature_cycle_pages(links: list[str]) -> list[str]:
    return sorted(
        name for name in links
        if re.fullmatch(r"Max_Temperature_(?:0[0-9]|1[0-9]|2[0-3])\.html", name)
    )


def date_selector_contract(source: str) -> dict:
    start = source.find("function getDateTime()")
    end = source.find("function getAvailableProjectionCount()", start)
    if start < 0 or end < 0:
        raise ValueError("dashboard date-selector function boundaries changed")
    block = source[start:end]
    required_fragments = (
        "while ( looptime < 24 )",
        "var day = utc.toLocaleDateString",
        "var hour = String(utc.getHours()).padStart(2, '0')",
        "${leftHTML}${hour}${newLeft}${hour}",
    )
    if any(fragment not in block for fragment in required_fragments):
        raise ValueError("dashboard rolling date/hour selector contract changed")
    return {
        "hours_in_selector": 24,
        "label_contains_utc_day_and_hour": True,
        "element_id_contains_hour_only": True,
        "selector_function_sha256": hashlib.sha256(block.encode("utf-8")).hexdigest(),
    }


def displayed_reference(page: str) -> tuple[str | None, str | None]:
    match = re.search(r"NBM v(?P<version>[0-9.]+)\s*-\s*Reference Time\s+(?P<reference>\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC)", page)
    if not match:
        return None, None
    return match.group("version"), match.group("reference")


def audit() -> dict:
    dashboard_response = request_page(DASHBOARD_URL)
    dashboard_html = dashboard_response["body"].decode("utf-8", errors="replace")
    selector_url = dashboard_script_url(dashboard_html)
    selector_response = request_page(selector_url)
    selector_source = selector_response["body"].decode("utf-8", errors="replace")
    if "../../../nbm/html/" not in selector_source or "cycname.slice(0,-1).trim()" not in selector_source:
        raise ValueError("dashboard's observed cycle-hour filename rule changed")
    date_selector = date_selector_contract(selector_source)

    index_response = request_page(HTML_ROOT_URL)
    index_parser = LinkParser()
    index_parser.feed(index_response["body"].decode("utf-8", errors="replace"))
    pages = temperature_cycle_pages(index_parser.links)
    expected_pages = [f"Max_Temperature_{hour:02d}.html" for hour in range(24)]
    if pages != expected_pages:
        raise ValueError("dashboard Max Temperature cycle-hour page inventory is incomplete or changed")

    selected_filename = selector_page("12z")
    page_response = request_page(urljoin(HTML_ROOT_URL, selected_filename))
    page_html = page_response["body"].decode("utf-8", errors="replace")
    version, reference = displayed_reference(page_html)
    target_reference = TARGET_CYCLE.strftime("%Y-%m-%d %H:%M UTC")
    date_specific_name = f"Max_Temperature_{TARGET_CYCLE:%Y%m%d%H}.html"
    captured_at = datetime.now(timezone.utc)
    target_age_minutes = (captured_at - TARGET_CYCLE).total_seconds() / 60
    displayed_time = datetime.strptime(reference, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc) if reference else None
    displayed_age_minutes = (captured_at - displayed_time).total_seconds() / 60 if displayed_time else None
    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "captured_at_utc": utc_now(),
        "target_cycle_utc": TARGET_CYCLE.isoformat().replace("+00:00", "Z"),
        "date_selector_contract": date_selector | {
            "target_cycle_age_minutes_at_capture": round(target_age_minutes, 3),
            "target_cycle_within_rolling_24_hour_selector": 0 <= target_age_minutes <= 1440,
        },
        "dashboard_page": {key: value for key, value in dashboard_response.items() if key != "body"},
        "selector_script": {
            key: value for key, value in selector_response.items() if key != "body"
        } | {
            "selector_rule": "../../../nbm/html/ + element name + '_' + selected cycle id without trailing z + '.html'",
            "cycle_id_used": "12z",
            "selected_filename": selected_filename,
            "source_sha256": selector_response["response_sha256"],
        },
        "public_directory_index": {
            key: value for key, value in index_response.items() if key != "body"
        } | {
            "max_temperature_cycle_pages": pages,
            "cycle_page_count": len(pages),
            "date_specific_target_filename": date_specific_name,
            "date_specific_target_filename_present": date_specific_name in index_parser.links,
        },
        "selected_cycle_hour_page": {
            key: value for key, value in page_response.items() if key != "body"
        } | {
            "displayed_version": version,
            "displayed_reference_time": reference,
            "matches_target_cycle": reference == target_reference,
            "displayed_reference_age_minutes_at_capture": round(displayed_age_minutes, 3) if displayed_age_minutes is not None else None,
        },
        "interpretation": {
            "dashboard_is_official_nws_product": False,
            "page_route_is_date_specific_archive": False,
            "run_specific_contributors_for_target_cycle_verified": False,
            "reason": "The dashboard builds a rolling 24-hour selector with UTC day/hour labels but hour-only element IDs, then loads one of 24 hour-named pages. The Nov 3 12Z target was within the selector horizon at capture, but the selected 12Z page still displayed Nov 2 12Z, older than that horizon. The page therefore cannot corroborate contributors for the target run.",
        },
        "forecast_grid_values_read": False,
        "targets_or_labels_read": False,
        "market_data_or_quotes_read": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = audit()
    output = args.output or Path("reports/research") / EXPERIMENT_ID / f"NBM_DASHBOARD_ROUTE_AUDIT_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": output.as_posix(),
        "target_cycle_utc": result["target_cycle_utc"],
        "cycle_page_count": result["public_directory_index"]["cycle_page_count"],
        "selected_page_reference": result["selected_cycle_hour_page"]["displayed_reference_time"],
        "matches_target_cycle": result["selected_cycle_hour_page"]["matches_target_cycle"],
        "date_specific_page_present": result["public_directory_index"]["date_specific_target_filename_present"],
        "target_within_24h_selector": result["date_selector_contract"]["target_cycle_within_rolling_24_hour_selector"],
        "selector_page_age_minutes": result["selected_cycle_hour_page"]["displayed_reference_age_minutes_at_capture"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
