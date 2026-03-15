"""Shared browser helper - single Chrome instance for all uploaders.

The bot uses its own Chrome profile directory (.chrome_profile/).
You log in ONCE (TikTok, YouTube, etc.) and it remembers your sessions.
This profile is separate from your real Chrome so both can run at the same time.

IMPORTANT: Only ONE Chrome instance can use a profile at a time.
Both TikTok and YouTube uploaders share the same driver via get_shared_driver().
"""
import os
import logging

logger = logging.getLogger(__name__)

BOT_PROFILE_DIR = os.path.join(os.path.dirname(__file__), ".chrome_profile")

_shared_driver = None


def create_driver():
    """Create a NEW Selenium Chrome WebDriver with a persistent bot profile.

    The profile is stored in .chrome_profile/ and persists logins across runs.
    Works even when your real Chrome browser is open.

    WARNING: Do not call this directly for uploads - use get_shared_driver() instead.
    Only use create_driver() for standalone tasks like --login / --login-yt.
    """
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
    except ImportError:
        logger.error("Selenium not installed. Run: pip install selenium webdriver-manager")
        return None

    os.makedirs(BOT_PROFILE_DIR, exist_ok=True)

    options = Options()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--start-maximized")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    # Persistent bot profile - logins saved here after first manual login
    options.add_argument(f"--user-data-dir={BOT_PROFILE_DIR}")
    options.add_argument("--profile-directory=Default")
    logger.info("Using bot Chrome profile: %s", BOT_PROFILE_DIR)

    try:
        from webdriver_manager.chrome import ChromeDriverManager
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)
    except Exception:
        try:
            driver = webdriver.Chrome(options=options)
        except Exception as e:
            logger.error("Could not start Chrome: %s", e)
            return None

    driver.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    return driver


def get_shared_driver():
    """Get or create the single shared browser instance.

    Both TikTok and YouTube uploaders use this same driver.
    Only one Chrome profile can be open at a time.
    """
    global _shared_driver
    if _shared_driver is None:
        _shared_driver = create_driver()
    return _shared_driver


def close_shared_driver():
    """Close the shared browser instance."""
    global _shared_driver
    if _shared_driver:
        try:
            _shared_driver.quit()
        except Exception:
            pass
        _shared_driver = None
