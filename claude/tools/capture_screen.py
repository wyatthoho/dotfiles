"""Save a screenshot of a web page or a desktop window, so a UI can be judged by eye.

    capture_screen.py page http://localhost:8501 report.png
    capture_screen.py page http://localhost:8501 empty.png --click "Week" --click "2026-12-28"
    capture_screen.py window "CSViewer" main.png

Pages open in the Microsoft Edge that comes with Windows, so no browser is
downloaded. Windows are found by part of their title (Windows only).
"""

import argparse
import sys
import time
from pathlib import Path

BROWSER_CHANNEL = "msedge"
PAGE_WIDTH = 1280
PAGE_HEIGHT = 900
SETTLE_SECONDS = 1.0
SETTLE_TIMEOUT_SECONDS = 20
CLICK_TIMEOUT_MILLISECONDS = 5000


def wait_until_settled(page) -> None:
    # Streamlit reports the page as loaded before it has drawn anything.
    deadline = time.monotonic() + SETTLE_TIMEOUT_SECONDS
    previous = None
    while time.monotonic() < deadline:
        current = page.screenshot()
        if current == previous and page.inner_text("body").strip():
            return
        previous = current
        time.sleep(SETTLE_SECONDS)
    print("Warning: the page was blank or still changing when captured.", file=sys.stderr)


def click_label_or_text(page, text: str) -> None:
    labelled = page.get_by_label(text).filter(visible=True)
    target = labelled if labelled.count() else page.get_by_text(text, exact=True).filter(visible=True)
    target.first.click(timeout=CLICK_TIMEOUT_MILLISECONDS)


def capture_page(url: str, output: Path, clicks: list[str], width: int, height: int, channel: str) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(url)
        wait_until_settled(page)
        for text in clicks:
            click_label_or_text(page, text)
            wait_until_settled(page)
        page.screenshot(path=output, full_page=True)
        browser.close()


def find_window(title: str) -> int:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    matches: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(handle, _):
        text = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(handle, text, len(text))
        if user32.IsWindowVisible(handle) and title.lower() in text.value.lower():
            matches[handle] = text.value
        return True

    user32.EnumWindows(collect, 0)
    if len(matches) != 1:
        raise SystemExit(f"Expected one window titled '{title}', found {len(matches)}: {list(matches.values())}")
    return next(iter(matches))


def capture_window(title: str, output: Path) -> None:
    if sys.platform != "win32":
        raise SystemExit("Window capture works only on Windows.")
    import ctypes

    from PIL import ImageGrab

    ctypes.windll.user32.SetProcessDPIAware()
    ImageGrab.grab(window=find_window(title)).save(output)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    kinds = parser.add_subparsers(dest="kind", required=True)

    page = kinds.add_parser("page", help="capture a web page")
    page.add_argument("url")
    page.add_argument("output", type=Path)
    page.add_argument("--click", action="append", default=[], metavar="TEXT",
                      help="first click the control with this label or text; repeat for several clicks")
    page.add_argument("--width", type=int, default=PAGE_WIDTH)
    page.add_argument("--height", type=int, default=PAGE_HEIGHT)
    page.add_argument("--browser", default=BROWSER_CHANNEL, help="Playwright channel, such as msedge or chrome")

    window = kinds.add_parser("window", help="capture a desktop window")
    window.add_argument("title")
    window.add_argument("output", type=Path)
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    if arguments.kind == "page":
        capture_page(arguments.url, arguments.output, arguments.click,
                     arguments.width, arguments.height, arguments.browser)
    else:
        capture_window(arguments.title, arguments.output)
    print(f"Saved {arguments.output.resolve()}")


if __name__ == "__main__":
    main()
