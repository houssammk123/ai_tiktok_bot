"""YouTube Shorts uploader using Selenium browser automation.

Uploads short-form videos to YouTube via YouTube Studio web interface.
Login once manually, cookies are saved for reuse.
"""
import os
import time
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

YT_COOKIES_FILE = os.path.join(os.path.dirname(__file__), "youtube_cookies.json")

def _get_shared_driver():
    """Get the shared browser instance from browser_helper."""
    from browser_helper import get_shared_driver
    return get_shared_driver()


def close_shared_driver():
    """Close the shared browser."""
    from browser_helper import close_shared_driver as _close
    _close()


def _save_cookies(driver):
    """Save YouTube cookies."""
    cookies = driver.get_cookies()
    with open(YT_COOKIES_FILE, "w") as f:
        json.dump(cookies, f)
    logger.info("YouTube cookies saved")


def _load_cookies(driver):
    """Load saved YouTube cookies."""
    if not os.path.exists(YT_COOKIES_FILE):
        return False
    with open(YT_COOKIES_FILE, "r") as f:
        cookies = json.load(f)
    driver.get("https://www.youtube.com")
    time.sleep(2)
    for cookie in cookies:
        try:
            driver.add_cookie(cookie)
        except Exception:
            pass
    driver.refresh()
    time.sleep(3)
    return True


def login_youtube_manual(driver=None):
    """Open YouTube for manual login."""
    own_driver = False
    if driver is None:
        from browser_helper import create_driver
        driver = create_driver()
        own_driver = True
    if not driver:
        return

    driver.get("https://accounts.google.com/signin/v2/identifier?service=youtube")
    print("\n" + "=" * 50)
    print("YOUTUBE MANUAL LOGIN REQUIRED")
    print("=" * 50)
    print("1. Log in to your Google/YouTube account in the browser")
    print("2. Make sure you can see YouTube Studio")
    print("3. Press ENTER to continue...")
    print("=" * 50)
    input()
    _save_cookies(driver)
    print("YouTube login saved!")

    if own_driver:
        driver.quit()


def upload_to_youtube(video_path, title, description, hashtags="", cover_path=None):
    """Upload a video as YouTube Short via YouTube Studio.

    Args:
        video_path: Path to the .mp4 video file.
        title: Video title (max 100 chars).
        description: Video description.
        hashtags: Hashtag string to append to description.
        cover_path: Path to thumbnail image (optional).

    Returns:
        True if upload succeeded, False otherwise.
    """
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.common.keys import Keys

    video_path = os.path.abspath(video_path)
    if not os.path.exists(video_path):
        logger.error("Video file not found: %s", video_path)
        return False

    driver = _get_shared_driver()
    if not driver:
        return False

    debug_dir = os.path.join(os.path.dirname(__file__), "output")
    full_description = f"{description}\n\n{hashtags}\n\n#Shorts".strip()
    # Keep title short for YouTube
    short_title = title[:95] if len(title) > 95 else title

    try:
        # Navigate to YouTube Studio upload
        driver.get("https://studio.youtube.com")
        time.sleep(5)

        # Check if logged in
        if "accounts.google.com" in driver.current_url:
            login_youtube_manual(driver)
            _save_cookies(driver)
            driver.get("https://studio.youtube.com")
            time.sleep(5)

        # Click the Create/Upload button
        try:
            create_btn = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, '#create-icon, [id="upload-icon"]'))
            )
            create_btn.click()
            time.sleep(2)
        except Exception:
            # Try the upload button directly
            try:
                driver.execute_script("""
                    var btns = document.querySelectorAll('ytcp-button, button');
                    for (var b of btns) {
                        var t = (b.innerText || '').trim().toLowerCase();
                        if (t.includes('upload') || t.includes('create')) {
                            b.click();
                            return;
                        }
                    }
                """)
                time.sleep(2)
            except Exception:
                pass

        # Click "Upload videos" from dropdown
        try:
            driver.execute_script("""
                var items = document.querySelectorAll('tp-yt-paper-item, ytcp-text-menu a, [id="text-item-0"]');
                for (var item of items) {
                    var t = (item.innerText || '').trim().toLowerCase();
                    if (t.includes('upload video')) {
                        item.click();
                        return;
                    }
                }
            """)
            time.sleep(3)
        except Exception:
            pass

        # Find file input and upload video
        file_input = None
        try:
            file_input = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="file"]'))
            )
        except Exception:
            # Try navigating directly to upload page
            driver.get("https://studio.youtube.com/channel/videos/upload?d=ud")
            time.sleep(5)
            try:
                file_input = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="file"]'))
                )
            except Exception:
                logger.error("Could not find YouTube file input")
                try:
                    driver.save_screenshot(os.path.join(debug_dir, "debug_yt_no_input.png"))
                except Exception:
                    pass
                return False

        file_input.send_keys(video_path)
        logger.info("YouTube: Video file selected")
        time.sleep(8)

        # Set title
        try:
            title_input = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, '#textbox[aria-label*="title" i], [id="title-textarea"] [id="textbox"]')
                )
            )
            title_input.clear()
            title_input.send_keys(Keys.CONTROL, "a")
            time.sleep(0.3)
            title_input.send_keys(short_title)
            logger.info("YouTube: Title set: %s", short_title[:50])
            time.sleep(1)
        except Exception as e:
            logger.warning("YouTube: Could not set title: %s", e)

        # Set description
        try:
            desc_inputs = driver.find_elements(By.CSS_SELECTOR,
                '#textbox[aria-label*="description" i], [id="description-textarea"] [id="textbox"]')
            for desc_input in desc_inputs:
                if desc_input.is_displayed():
                    desc_input.click()
                    time.sleep(0.5)
                    desc_input.send_keys(Keys.CONTROL, "a")
                    time.sleep(0.3)
                    desc_input.send_keys(full_description)
                    logger.info("YouTube: Description set")
                    break
            time.sleep(1)
        except Exception as e:
            logger.warning("YouTube: Could not set description: %s", e)

        # Upload thumbnail if available
        if cover_path and os.path.exists(cover_path):
            cover_path = os.path.abspath(cover_path)
            try:
                # Click "Upload thumbnail" button
                driver.execute_script("""
                    var btns = document.querySelectorAll('button, ytcp-button');
                    for (var b of btns) {
                        var t = (b.innerText || '').trim().toLowerCase();
                        if (t.includes('upload thumbnail') || t.includes('upload custom thumbnail')) {
                            b.click();
                            return true;
                        }
                    }
                    return false;
                """)
                time.sleep(2)

                # Find thumbnail file input
                thumb_inputs = driver.find_elements(By.CSS_SELECTOR, 'input[type="file"]')
                for inp in thumb_inputs:
                    accept = inp.get_attribute("accept") or ""
                    if "image" in accept.lower():
                        inp.send_keys(cover_path)
                        logger.info("YouTube: Thumbnail uploaded")
                        time.sleep(3)
                        break
            except Exception as e:
                logger.warning("YouTube: Could not upload thumbnail: %s", e)

        # Select "No, it's not made for kids"
        try:
            driver.execute_script("""
                var radios = document.querySelectorAll('[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"] tp-yt-paper-radio-button, #radioLabel');
                for (var r of radios) {
                    var t = (r.innerText || '').trim().toLowerCase();
                    if (t.includes('not made for kids') || t.includes('no,')) {
                        r.click();
                        return;
                    }
                }
            """)
            time.sleep(1)
        except Exception:
            pass

        try:
            driver.save_screenshot(os.path.join(debug_dir, "debug_yt_details.png"))
        except Exception:
            pass

        # Click through the steps: Next -> Next -> Next -> Publish/Upload
        for step in range(3):
            try:
                next_btn = driver.find_element(By.CSS_SELECTOR, '#next-button')
                if next_btn.is_displayed():
                    next_btn.click()
                    logger.info("YouTube: Clicked Next (step %d)", step + 1)
                    time.sleep(3)
            except Exception:
                try:
                    driver.execute_script("""
                        var btns = document.querySelectorAll('ytcp-button');
                        for (var b of btns) {
                            var t = (b.innerText || '').trim().toLowerCase();
                            if (t === 'next') {
                                b.click();
                                return;
                            }
                        }
                    """)
                    time.sleep(3)
                except Exception:
                    pass

        # Wait for video processing
        time.sleep(5)

        # Select visibility: Public
        try:
            driver.execute_script("""
                var radios = document.querySelectorAll('tp-yt-paper-radio-button, [name="PUBLIC"]');
                for (var r of radios) {
                    var t = (r.innerText || '').trim().toLowerCase();
                    if (t.includes('public')) {
                        r.click();
                        return;
                    }
                }
            """)
            time.sleep(2)
        except Exception:
            pass

        try:
            driver.save_screenshot(os.path.join(debug_dir, "debug_yt_visibility.png"))
        except Exception:
            pass

        # Click Publish/Done
        published = False
        try:
            done_btn = driver.find_element(By.CSS_SELECTOR, '#done-button')
            if done_btn.is_displayed():
                done_btn.click()
                published = True
                logger.info("YouTube: Clicked Publish!")
        except Exception:
            pass

        if not published:
            try:
                driver.execute_script("""
                    var btns = document.querySelectorAll('ytcp-button, button');
                    for (var b of btns) {
                        var t = (b.innerText || '').trim().toLowerCase();
                        if (t === 'publish' || t === 'done' || t === 'upload') {
                            b.click();
                            return true;
                        }
                    }
                    return false;
                """)
                published = True
                logger.info("YouTube: Published via JS")
            except Exception:
                pass

        if published:
            print("[YOUTUBE] Video published as Short!")
            time.sleep(5)
            _save_cookies(driver)

            # Close the success dialog if present
            try:
                driver.execute_script("""
                    var btns = document.querySelectorAll('ytcp-button, button');
                    for (var b of btns) {
                        var t = (b.innerText || '').trim().toLowerCase();
                        if (t === 'close' || t === 'got it') {
                            b.click();
                            return;
                        }
                    }
                """)
            except Exception:
                pass

            time.sleep(5)
            return True
        else:
            logger.warning("YouTube: Could not find Publish button")
            try:
                driver.save_screenshot(os.path.join(debug_dir, "debug_yt_publish_fail.png"))
            except Exception:
                pass
            return False

    except Exception as e:
        logger.error("YouTube upload failed: %s", e)
        try:
            driver.save_screenshot(os.path.join(debug_dir, "debug_yt_error.png"))
        except Exception:
            pass
        return False


if __name__ == "__main__":
    print("YouTube Uploader - Test Mode")
    print("To test, run: python youtube_uploader.py <video_path>")

    import sys
    if len(sys.argv) > 1:
        upload_to_youtube(sys.argv[1], "Test Short", "Test upload #Shorts")
        close_shared_driver()
