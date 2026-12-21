"""Verify the built citizen shell installs and opens offline without caching API data."""

import os

from playwright.sync_api import expect, sync_playwright


def main():
    site = os.environ["TRAXIS_TEST_UI"]
    executable = os.getenv("TRAXIS_TEST_CHROMIUM")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        page.goto(site + "/report.html")
        expect(page.get_by_role("heading", name="Report a missing vehicle")).to_be_visible()
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        keys = page.evaluate("""async () => {
            const cache = await caches.open('traxis-citizen-shell-v1')
            return (await cache.keys()).map(request => new URL(request.url).pathname)
        }""")
        assert "/report.html" in keys and any(path.startswith("/assets/report-") for path in keys), keys
        assert all(path == "/report.html" or path.startswith("/assets/") for path in keys), keys
        context.set_offline(True)
        page.reload()
        expect(page.get_by_role("heading", name="Report a missing vehicle")).to_be_visible()
        page.get_by_role("button", name="Track a report").click()
        expect(page.get_by_text("The request failed. Check your details and try again.", exact=False)).to_be_visible()
        browser.close()
    print("Citizen install shell opens offline and report access still requires the API.")


if __name__ == "__main__":
    main()
