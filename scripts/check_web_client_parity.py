"""Compare the operations twscrape sends as the web client (api.WEB_CLIENT_REQUESTS) with today's x.com web client.

Reads only public x.com pages and scripts, with no account. For each operation it checks the queryId, the feature
switch names and their order, and that every field toggle is one the web client declares, in its order. The values
the web client sends are not in its scripts; tests/browser_capture holds them. Writes a JSON report and exits 1 on
any difference, so a scheduled run notices a new X build.

    python scripts/check_web_client_parity.py [report.json]
"""

import asyncio
import json
import re
import sys
from datetime import datetime, timezone

from curl_cffi.requests import AsyncSession

from twscrape import api

# The legacy responsive-web app (whose operations twscrape uses) still serves routes not ported to x-web.
PAGE = "https://x.com/i/embed"
MAIN_SCRIPT = re.compile(r"https://abs\.twimg\.com/responsive-web/client-web/main\.[0-9a-f]+\.js")


def declared(script: str, operation: str) -> dict | None:
    m = re.search(
        r'queryId:"([\w-]+)",operationName:"%s",operationType:"query",'
        r"metadata:\{featureSwitches:\[([^\]]*)\],fieldToggles:\[([^\]]*)\]" % operation,
        script,
    )
    if not m:
        return None
    names = lambda text: re.findall(r'"([^"]+)"', text)  # noqa: E731
    return {"queryId": m[1], "features": names(m[2]), "fieldToggles": names(m[3])}


def compare(operation: str, live: dict | None) -> list[str]:
    if live is None:
        return [f"{operation}: not found in the web client's script"]
    ours = api.WEB_CLIENT_REQUESTS[operation]
    query_id = getattr(api, f"OP_{operation}").split("/")[0]
    problems = []
    if query_id != live["queryId"]:
        problems.append(f"{operation}: queryId {query_id}, web client {live['queryId']}")
    if list(ours.features) != live["features"]:
        missing = [n for n in live["features"] if n not in ours.features]
        extra = [n for n in ours.features if n not in live["features"]]
        problems.append(
            f"{operation}: features differ (missing {missing}, extra {extra}, or order)"
        )
    toggles = list(ours.field_toggles)
    if [n for n in live["fieldToggles"] if n in toggles] != toggles:
        problems.append(
            f"{operation}: field toggles {toggles} not among {live['fieldToggles']} in order"
        )
    return problems


async def main(report_path: str) -> int:
    async with AsyncSession(impersonate="chrome", timeout=60) as session:
        page = (await session.get(PAGE)).text
        script_url = MAIN_SCRIPT.search(page)
        if not script_url:
            raise SystemExit(f"no client-web main script on {PAGE}")
        script = (await session.get(script_url[0])).text

    problems = [p for op in api.WEB_CLIENT_REQUESTS for p in compare(op, declared(script, op))]
    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "script": script_url[0],
        "operations": list(api.WEB_CLIENT_REQUESTS),
        "problems": problems,
    }
    with open(report_path, "w") as fp:
        json.dump(report, fp, indent=1)
    print(json.dumps(report, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "web_client_parity.json")))
