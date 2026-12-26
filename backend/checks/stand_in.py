"""Answers in place of the application systems, so that no real form is sent."""

import json
import re
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Route

# Greenhouse's own upload code can't be answered from outside, so it is faked here.
_FAKE_UPLOAD = """(() => {
  const { open, send } = XMLHttpRequest.prototype
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.address = String(url)
    return open.call(this, method, url, ...rest)
  }
  XMLHttpRequest.prototype.send = function (body) {
    if (!this.address.includes("amazonaws.com")) return send.call(this, body)
    Object.defineProperty(this, "status", { value: 201 })
    this.upload.onprogress?.({ loaded: 1, total: 1 })
    setTimeout(() => this.onloadend?.(), 50)
  }
})()"""
_UPLOAD_URL = "https://jobs.ashbyhq.com/stand-in-upload"
# These only read the form's questions, and look up a city by name.
_ASHBY_READS = ("ApiJobPosting", "ApiAutocompleteGeoLocation")


class StandIn:
    """Stops every request that could send something, and remembers the answers."""

    def __init__(self, context: BrowserContext) -> None:
        # What Ashby would have received, by field.
        self.received: dict[str, object] = {}
        self._form: dict = {}
        context.add_init_script(_FAKE_UPLOAD)
        context.route("**/*", self._answer)

    def _answer(self, route: Route) -> None:
        request = route.request
        address = urlsplit(request.url)
        if request.method in ("GET", "HEAD", "OPTIONS"):
            route.continue_()
        elif address.netloc.endswith("amazonaws.com"):
            route.fulfill(
                status=201,
                headers={"access-control-allow-origin": "*"},
                content_type="application/xml",
                body="<PostResponse><Key>none</Key></PostResponse>",
            )
        elif request.url == _UPLOAD_URL:
            route.fulfill(status=204)
        elif address.netloc == "jobs.ashbyhq.com" and (
            operation := re.search(r"\bop=(\w+)", address.query)
        ):
            self._answer_ashby(route, operation[1])
        else:
            route.abort()

    def _answer_ashby(self, route: Route, operation: str) -> None:
        if operation in _ASHBY_READS:
            response = route.fetch()
            if operation == "ApiJobPosting":
                self._form = response.json()["data"]["jobPosting"]["applicationForm"]
            route.fulfill(response=response)
            return
        sent = json.loads(route.request.post_data or "{}").get("variables", {})
        if operation == "ApiSetFormValue":
            self._keep(sent["path"], {"__typename": "JSONBox", "value": sent["value"]})
            route.fulfill(json={"data": {"setFormValue": self._form}})
        elif operation == "ApiSetFormValueToFile":
            file = {"__typename": "File", "id": "none", "filename": "resume.pdf"}
            self._keep(sent["path"], file)
            route.fulfill(json={"data": {"setFormValueToFile": self._form}})
        elif operation == "ApiCreateFileUploadHandle":
            handle = {
                "__typename": "FileUploadHandle",
                "handle": "none",
                "url": _UPLOAD_URL,
                "fields": {},
            }
            route.fulfill(json={"data": {"fileUploadHandle": handle}})
        else:
            route.abort()

    def _keep(self, path: str, value: dict) -> None:
        self.received[path] = value.get("value", value)
        for section in self._form["sections"]:
            for entry in section["fieldEntries"]:
                if entry["field"]["path"] == path:
                    entry["fieldValue"] = value
