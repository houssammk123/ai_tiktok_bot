"""TikTok video uploader using browser automation (Selenium).

This uploads videos to TikTok automatically using the web interface.
You need to log in once manually, and the session cookies are saved for reuse.
"""
import os
import time
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

COOKIES_FILE = os.path.join(os.path.dirname(__file__), "tiktok_cookies.json")
UPLOAD_LOCK_FILE = os.path.join(os.path.dirname(__file__), ".upload.lock")

def _acquire_upload_lock(timeout=300):
    """Acquire a file-based lock to prevent concurrent uploads.

    Returns True if lock acquired, False if another upload is in progress.
    Stale locks older than `timeout` seconds are automatically removed.
    """
    if os.path.exists(UPLOAD_LOCK_FILE):
        try:
            lock_age = time.time() - os.path.getmtime(UPLOAD_LOCK_FILE)
            if lock_age < timeout:
                with open(UPLOAD_LOCK_FILE, "r") as f:
                    info = f.read().strip()
                logger.warning(
                    "Upload already in progress (lock age: %.0fs). Info: %s",
                    lock_age, info
                )
                return False
            else:
                logger.info("Removing stale upload lock (age: %.0fs)", lock_age)
                os.remove(UPLOAD_LOCK_FILE)
        except OSError:
            pass

    try:
        with open(UPLOAD_LOCK_FILE, "w") as f:
            f.write(f"pid={os.getpid()} time={time.strftime('%Y-%m-%d %H:%M:%S')}")
        return True
    except OSError as e:
        logger.error("Could not create upload lock: %s", e)
        return False


def _release_upload_lock():
    """Release the upload lock file."""
    try:
        if os.path.exists(UPLOAD_LOCK_FILE):
            os.remove(UPLOAD_LOCK_FILE)
    except OSError:
        pass


def _get_shared_driver():
    """Get the shared browser instance from browser_helper."""
    from browser_helper import get_shared_driver
    return get_shared_driver()


def close_shared_driver():
    """Close the shared browser when done with all uploads."""
    from browser_helper import close_shared_driver as _close
    _close()
    _release_upload_lock()


def save_cookies(driver):
    """Save browser cookies to file."""
    cookies = driver.get_cookies()
    with open(COOKIES_FILE, "w") as f:
        json.dump(cookies, f)
    logger.info("Cookies saved to %s", COOKIES_FILE)


def load_cookies(driver):
    """Load saved cookies into browser."""
    if not os.path.exists(COOKIES_FILE):
        return False
    with open(COOKIES_FILE, "r") as f:
        cookies = json.load(f)
    driver.get("https://www.tiktok.com")
    time.sleep(2)
    for cookie in cookies:
        try:
            driver.add_cookie(cookie)
        except Exception:
            pass
    driver.refresh()
    time.sleep(3)
    return True


def login_manual(driver):
    """Open TikTok login page for manual login."""
    driver.get("https://www.tiktok.com/login")
    print("\n" + "=" * 50)
    print("MANUAL LOGIN REQUIRED")
    print("=" * 50)
    print("1. Log in to your TikTok account in the browser")
    print("2. Once logged in, come back here")
    print("3. Press ENTER to continue...")
    print("=" * 50)
    input()
    save_cookies(driver)
    print("Login saved! You won't need to log in again.")


def upload_video(video_path, description, hashtags="", cover_path=None):
    """Upload a video to TikTok using shared browser session.

    Args:
        video_path: Path to the .mp4 video file.
        description: Video caption/description.
        hashtags: Hashtag string to append.
        cover_path: Path to a cover/thumbnail image (.jpg/.png).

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

    # Prevent concurrent uploads
    if not _acquire_upload_lock():
        logger.error("Skipping upload - another upload is already in progress.")
        return False

    caption = f"{description} {hashtags}".strip()

    driver = _get_shared_driver()
    if not driver:
        _release_upload_lock()
        return False

    try:
        # Force full page reset - go to blank page first
        driver.get("about:blank")
        time.sleep(2)

        # Navigate to upload page
        upload_url = "https://www.tiktok.com/creator#/upload?scene=creator_center"
        driver.get(upload_url)
        time.sleep(8)

        # Check if we need to login again
        if "login" in driver.current_url.lower():
            login_manual(driver)
            save_cookies(driver)
            driver.get(upload_url)
            time.sleep(8)

        # Wait for file input to appear (retry with full page reload)
        file_input = None
        for attempt in range(5):
            try:
                file_input = WebDriverWait(driver, 8).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="file"]'))
                )
                if file_input:
                    break
            except Exception:
                logger.info("File input not found (attempt %d), reloading page...", attempt + 1)
                driver.get("about:blank")
                time.sleep(2)
                driver.get(upload_url)
                time.sleep(8)

        if file_input is None:
            logger.error("Could not find file input after multiple attempts")
            return False

        # Upload the video file
        try:
            file_input.send_keys(video_path)
            logger.info("Video file selected: %s", video_path)
        except Exception as e:
            logger.error("Could not upload file: %s", e)
            return False

        # Wait for video to process
        time.sleep(15)

        # Upload cover image - REQUIRED steps:
        # 1) Click "Edit cover" -> modal opens on "Select cover" tab
        # 2) Click "Upload cover" tab
        # 3) Upload the cover image file
        # 4) Click "Confirm"
        # Caption is set AFTER cover because TikTok resets description on cover confirm.
        cover_set = False
        debug_dir = os.path.join(os.path.dirname(__file__), "output")

        if cover_path and os.path.exists(cover_path):
            cover_path = os.path.abspath(cover_path)
        else:
            logger.error("Cover image not found: %s", cover_path)
            cover_path = None

        if cover_path:
            for cover_attempt in range(3):
                if cover_set:
                    break
                if cover_attempt > 0:
                    logger.info("Retrying cover (attempt %d/3)...", cover_attempt + 1)
                    try:
                        from selenium.webdriver.common.action_chains import ActionChains
                        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                        time.sleep(3)
                    except Exception:
                        pass

                try:
                    # STEP 1: Click "Edit cover"
                    edit_cover_clicked = False
                    try:
                        edit_cover_clicked = driver.execute_script("""
                            var els = document.querySelectorAll('div, span, button, a, p, label');
                            for (var el of els) {
                                var t = (el.innerText || '').trim().toLowerCase();
                                if ((t === 'edit cover' || t === 'change cover')
                                    && el.offsetParent !== null) {
                                    el.scrollIntoView(true);
                                    el.click();
                                    return true;
                                }
                            }
                            return false;
                        """)
                        if edit_cover_clicked:
                            logger.info("Clicked 'Edit cover'")
                    except Exception:
                        pass

                    if not edit_cover_clicked:
                        try:
                            elements = driver.find_elements(By.XPATH,
                                '//*[contains(translate(text(), "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"), "edit cover")]')
                            for el in elements:
                                if el.is_displayed():
                                    driver.execute_script("arguments[0].click();", el)
                                    edit_cover_clicked = True
                                    logger.info("Clicked edit cover via XPATH")
                                    break
                        except Exception:
                            pass

                    if not edit_cover_clicked:
                        logger.warning("Could not find 'Edit cover' (attempt %d)", cover_attempt + 1)
                        try:
                            driver.save_screenshot(os.path.join(debug_dir, f"debug_no_editcover_{cover_attempt}.png"))
                        except Exception:
                            pass
                        continue

                    time.sleep(5)
                    try:
                        driver.save_screenshot(os.path.join(debug_dir, f"debug_cover_modal_{cover_attempt}.png"))
                    except Exception:
                        pass

                    # STEP 2: Click "Upload cover" tab
                    upload_tab_clicked = False
                    try:
                        upload_tab_clicked = driver.execute_script("""
                            var tabs = document.querySelectorAll('.cover-edit-tab');
                            for (var tab of tabs) {
                                var t = (tab.innerText || '').trim().toLowerCase();
                                if (t === 'upload cover' || t.includes('upload')) {
                                    tab.click();
                                    return true;
                                }
                            }
                            var els = document.querySelectorAll('div, span, button, a, li');
                            for (var el of els) {
                                var t = (el.innerText || '').trim().toLowerCase();
                                if (t === 'upload cover' && el.offsetParent !== null) {
                                    el.click();
                                    return true;
                                }
                            }
                            return false;
                        """)
                        if upload_tab_clicked:
                            logger.info("Clicked 'Upload cover' tab")
                            time.sleep(3)
                    except Exception:
                        pass

                    if not upload_tab_clicked:
                        logger.warning("Could not click 'Upload cover' tab (attempt %d)", cover_attempt + 1)
                        try:
                            driver.save_screenshot(os.path.join(debug_dir, f"debug_no_uploadtab_{cover_attempt}.png"))
                        except Exception:
                            pass
                        try:
                            from selenium.webdriver.common.action_chains import ActionChains
                            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                            time.sleep(2)
                        except Exception:
                            pass
                        continue

                    time.sleep(3)
                    try:
                        driver.save_screenshot(os.path.join(debug_dir, f"debug_upload_tab_{cover_attempt}.png"))
                    except Exception:
                        pass

                    # STEP 3: Upload the cover image file
                    file_sent = False

                    # Method A: Find input inside .upload-image-container
                    try:
                        cover_input = driver.execute_script("""
                            var c = document.querySelector('.upload-image-container');
                            if (c) {
                                var inp = c.querySelector('input[type="file"]');
                                if (inp) return inp;
                            }
                            var inputs = document.querySelectorAll('input[type="file"]');
                            for (var inp of inputs) {
                                var accept = (inp.getAttribute('accept') || '').toLowerCase();
                                if (accept.includes('image') && !accept.includes('video')) {
                                    return inp;
                                }
                            }
                            return null;
                        """)
                        if cover_input:
                            cover_input.send_keys(cover_path)
                            file_sent = True
                            logger.info("Cover image file uploaded")
                            time.sleep(6)
                    except Exception as e:
                        logger.info("Container input failed: %s", e)

                    # Method B: Find by accept attribute directly
                    if not file_sent:
                        all_inputs = driver.find_elements(By.CSS_SELECTOR, 'input[type="file"]')
                        logger.info("File inputs on page: %d", len(all_inputs))
                        for inp in all_inputs:
                            try:
                                accept = inp.get_attribute("accept") or ""
                                if "image" in accept.lower() and "video" not in accept.lower():
                                    inp.send_keys(cover_path)
                                    file_sent = True
                                    logger.info("Cover sent to input (accept='%s')", accept[:40])
                                    time.sleep(6)
                                    break
                            except Exception:
                                continue

                    # Method C: Make hidden input visible then send
                    if not file_sent:
                        try:
                            made_visible = driver.execute_script("""
                                var inputs = document.querySelectorAll('input[type="file"]');
                                for (var inp of inputs) {
                                    var accept = (inp.getAttribute('accept') || '').toLowerCase();
                                    if (accept.includes('image') && !accept.includes('video')) {
                                        inp.style.display = 'block';
                                        inp.style.position = 'relative';
                                        return true;
                                    }
                                }
                                return false;
                            """)
                            if made_visible:
                                time.sleep(1)
                                for inp in driver.find_elements(By.CSS_SELECTOR, 'input[type="file"][accept*="image"]'):
                                    try:
                                        inp.send_keys(cover_path)
                                        file_sent = True
                                        logger.info("Cover sent after making input visible")
                                        time.sleep(6)
                                        break
                                    except Exception:
                                        pass
                        except Exception:
                            pass

                    if not file_sent:
                        logger.warning("Could not upload cover file (attempt %d)", cover_attempt + 1)
                        try:
                            driver.save_screenshot(os.path.join(debug_dir, f"debug_no_fileinput_{cover_attempt}.png"))
                        except Exception:
                            pass
                        try:
                            from selenium.webdriver.common.action_chains import ActionChains
                            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                            time.sleep(2)
                        except Exception:
                            pass
                        continue

                    try:
                        driver.save_screenshot(os.path.join(debug_dir, f"debug_file_uploaded_{cover_attempt}.png"))
                    except Exception:
                        pass

                    # STEP 4: Wait for image to fully load in the cropper
                    time.sleep(10)

                    # Dismiss any popup that might be blocking (e.g. "Got it" popup)
                    for _popup_round in range(3):
                        try:
                            dismissed = driver.execute_script("""
                                var dismissed = false;
                                var btns = document.querySelectorAll('button');
                                for (var b of btns) {
                                    var t = (b.innerText || '').trim().toLowerCase();
                                    if ((t === 'got it' || t === 'ok' || t === 'dismiss')
                                        && b.offsetParent !== null) {
                                        b.click();
                                        dismissed = true;
                                    }
                                }
                                return dismissed;
                            """)
                            if dismissed:
                                logger.info("Dismissed popup (round %d)", _popup_round + 1)
                                time.sleep(2)
                            else:
                                break
                        except Exception:
                            break

                    # Take screenshot right before clicking Confirm
                    try:
                        driver.save_screenshot(os.path.join(debug_dir, f"debug_before_confirm_{cover_attempt}.png"))
                    except Exception:
                        pass

                    # Now click the Confirm button INSIDE the cover modal.
                    # CRITICAL: Use real browser clicks (ActionChains / Selenium .click()),
                    # NOT JavaScript .click(), because JS click closes the modal but
                    # does NOT trigger React's synthetic event to actually SAVE the cover.
                    confirmed = False
                    from selenium.webdriver.common.action_chains import ActionChains

                    # Method A (PRIMARY): ActionChains real click on Confirm button
                    try:
                        footer_btns = driver.find_elements(By.CSS_SELECTOR,
                            '.cover-edit-footer button')
                        logger.info("Footer buttons found: %d", len(footer_btns))
                        for btn in footer_btns:
                            btn_text = btn.text.strip().lower()
                            logger.info("  Footer button text: '%s', displayed: %s", btn_text, btn.is_displayed())
                            if 'confirm' in btn_text and btn.is_displayed():
                                # Scroll into view first
                                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
                                time.sleep(1)
                                # Real browser click via ActionChains
                                ActionChains(driver).move_to_element(btn).pause(1).click().perform()
                                confirmed = True
                                logger.info("Cover confirmed via ActionChains (PRIMARY)")
                                time.sleep(5)
                                break
                    except Exception as e:
                        logger.info("ActionChains confirm failed: %s", e)

                    # Method B: Selenium .click() on the button element
                    if not confirmed:
                        try:
                            footer_btns = driver.find_elements(By.CSS_SELECTOR,
                                '.cover-edit-footer button')
                            for btn in footer_btns:
                                if 'confirm' in btn.text.strip().lower() and btn.is_displayed():
                                    btn.click()
                                    confirmed = True
                                    logger.info("Cover confirmed via Selenium .click()")
                                    time.sleep(5)
                                    break
                        except Exception as e:
                            logger.info("Selenium click confirm failed: %s", e)

                    # Method C: XPATH for Confirm button, then ActionChains click
                    if not confirmed:
                        try:
                            btn = driver.find_element(By.XPATH,
                                '//div[contains(@class, "cover-edit")]//button[.//text()[normalize-space()="Confirm"]]')
                            if btn.is_displayed():
                                ActionChains(driver).move_to_element(btn).pause(1).click().perform()
                                confirmed = True
                                logger.info("Cover confirmed via XPATH + ActionChains")
                                time.sleep(5)
                        except Exception:
                            pass

                    # Method D: Find by TUXButton--primary class, Selenium click
                    if not confirmed:
                        try:
                            btns = driver.find_elements(By.CSS_SELECTOR,
                                '.cover-edit-footer button.TUXButton--primary')
                            for btn in btns:
                                if btn.is_displayed():
                                    ActionChains(driver).move_to_element(btn).pause(1).click().perform()
                                    confirmed = True
                                    logger.info("Cover confirmed via TUXButton--primary + ActionChains")
                                    time.sleep(5)
                                    break
                        except Exception:
                            pass

                    # Method E (LAST RESORT): Full mouse event dispatch via JS
                    if not confirmed:
                        try:
                            confirmed = driver.execute_script("""
                                var footer = document.querySelector('.cover-edit-footer');
                                if (!footer) return false;
                                var btns = footer.querySelectorAll('button');
                                for (var b of btns) {
                                    var t = (b.innerText || '').trim().toLowerCase();
                                    if (t === 'confirm') {
                                        var rect = b.getBoundingClientRect();
                                        var cx = rect.left + rect.width / 2;
                                        var cy = rect.top + rect.height / 2;
                                        ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(function(evtType) {
                                            var evt = new PointerEvent(evtType, {
                                                bubbles: true, cancelable: true, view: window,
                                                clientX: cx, clientY: cy,
                                                pointerId: 1, pointerType: 'mouse'
                                            });
                                            b.dispatchEvent(evt);
                                        });
                                        return true;
                                    }
                                }
                                return false;
                            """)
                            if confirmed:
                                logger.info("Cover confirmed via PointerEvent dispatch")
                                time.sleep(5)
                        except Exception:
                            pass

                    try:
                        driver.save_screenshot(os.path.join(debug_dir, f"debug_after_confirm_{cover_attempt}.png"))
                    except Exception:
                        pass

                    # Verify cover was actually applied by checking if modal closed
                    time.sleep(3)
                    modal_gone = driver.execute_script("""
                        var m = document.querySelector('.cover-edit-container');
                        return !m || m.offsetParent === null;
                    """)
                    logger.info("After confirm - modal gone: %s, confirmed: %s", modal_gone, confirmed)

                    # If modal is still open, dismiss popups and try Confirm again
                    if not modal_gone:
                        for _retry in range(2):
                            logger.warning("Modal still open, retrying confirm (retry %d)...", _retry + 1)
                            try:
                                # Dismiss any overlay popup first
                                driver.execute_script("""
                                    var btns = document.querySelectorAll('button');
                                    for (var b of btns) {
                                        var t = (b.innerText || '').trim().toLowerCase();
                                        if ((t === 'got it' || t === 'ok' || t === 'dismiss')
                                            && b.offsetParent !== null) {
                                            b.click();
                                        }
                                    }
                                """)
                                time.sleep(2)
                                # Click Confirm with ActionChains
                                footer_btns = driver.find_elements(By.CSS_SELECTOR,
                                    '.cover-edit-footer button')
                                for btn in footer_btns:
                                    if 'confirm' in btn.text.strip().lower() and btn.is_displayed():
                                        ActionChains(driver).move_to_element(btn).pause(1).click().perform()
                                        break
                                time.sleep(5)
                                modal_gone = driver.execute_script("""
                                    var m = document.querySelector('.cover-edit-container');
                                    return !m || m.offsetParent === null;
                                """)
                                if modal_gone:
                                    confirmed = True
                                    logger.info("Confirm succeeded on retry %d", _retry + 1)
                                    break
                            except Exception:
                                pass

                    # After modal closes, check that the cover thumbnail actually changed
                    if confirmed and modal_gone:
                        time.sleep(3)
                        # Take screenshot to verify cover thumbnail is not black
                        try:
                            driver.save_screenshot(os.path.join(debug_dir, f"debug_cover_thumbnail_{cover_attempt}.png"))
                        except Exception:
                            pass
                        cover_set = True
                        logger.info("Cover image uploaded and confirmed!")
                    elif not modal_gone:
                        logger.warning("Cover modal never closed (attempt %d)", cover_attempt + 1)
                        try:
                            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                            time.sleep(2)
                        except Exception:
                            pass
                    else:
                        logger.warning("Could not click Confirm (attempt %d)", cover_attempt + 1)
                        try:
                            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                            time.sleep(2)
                        except Exception:
                            pass

                except Exception as e:
                    logger.warning("Cover error (attempt %d): %s", cover_attempt + 1, e)
                    try:
                        driver.save_screenshot(os.path.join(debug_dir, f"debug_cover_error_{cover_attempt}.png"))
                    except Exception:
                        pass
                    try:
                        from selenium.webdriver.common.action_chains import ActionChains
                        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                        time.sleep(2)
                    except Exception:
                        pass

        # STOP if cover was not set - do NOT post without cover
        if not cover_set:
            logger.error("ABORTING: Cover image was NOT uploaded. Will not post.")
            print("[TIKTOK] ERROR: Cover not set. Video NOT posted.")
            try:
                driver.save_screenshot(os.path.join(debug_dir, "debug_cover_FAILED.png"))
            except Exception:
                pass
            _release_upload_lock()
            return False

        # Wait and dismiss any "Got it" or promo popups before setting caption
        time.sleep(5)
        try:
            driver.execute_script("""
                var btns = document.querySelectorAll('button');
                for (var b of btns) {
                    var t = (b.innerText || '').trim().toLowerCase();
                    if ((t === 'got it' || t === 'ok' || t === 'dismiss' || t === 'skip')
                        && b.offsetParent !== null) {
                        b.click();
                    }
                }
            """)
            time.sleep(2)
        except Exception:
            pass

        # Set caption AFTER cover (TikTok resets description when cover is confirmed)
        caption_set = False
        try:
            time.sleep(2)

            # Method 1: ActionChains - click, select all, delete, type
            try:
                from selenium.webdriver.common.action_chains import ActionChains
                editor = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located(
                        (By.CSS_SELECTOR, '[contenteditable="true"]')
                    )
                )
                actions = ActionChains(driver)
                actions.move_to_element(editor).click().perform()
                time.sleep(0.5)
                # Select all and delete existing text
                actions.key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).perform()
                time.sleep(0.3)
                actions.send_keys(Keys.DELETE).perform()
                time.sleep(0.3)
                # Type the caption
                actions.send_keys(caption).perform()
                time.sleep(1)
                # Click outside to deselect
                try:
                    driver.find_element(By.TAG_NAME, "body").click()
                except Exception:
                    pass
                caption_set = True
                logger.info("Caption set via ActionChains: %s", caption[:50])
            except Exception as e:
                logger.info("ActionChains caption failed: %s", e)

            # Method 2: JavaScript - set innerText + trigger input event
            if not caption_set:
                try:
                    editors = driver.find_elements(By.CSS_SELECTOR, '[contenteditable="true"]')
                    for editor in editors:
                        if editor.is_displayed():
                            driver.execute_script("arguments[0].focus();", editor)
                            time.sleep(0.5)
                            driver.execute_script("arguments[0].innerText = '';", editor)
                            time.sleep(0.3)
                            driver.execute_script(
                                "arguments[0].innerText = arguments[1];", editor, caption
                            )
                            driver.execute_script("""
                                var event = new Event('input', { bubbles: true });
                                arguments[0].dispatchEvent(event);
                            """, editor)
                            caption_set = True
                            logger.info("Caption set via JS: %s", caption[:50])
                            break
                except Exception:
                    pass

            # Method 3: textarea/input fallback
            if not caption_set:
                try:
                    inputs = driver.find_elements(By.CSS_SELECTOR, 'textarea, input[type="text"]')
                    for inp in inputs:
                        if inp.is_displayed():
                            inp.clear()
                            inp.send_keys(caption)
                            caption_set = True
                            logger.info("Caption set via input: %s", caption[:50])
                            break
                except Exception:
                    pass

            if not caption_set:
                logger.warning("Could not set caption")
        except Exception as e:
            logger.warning("Caption error: %s", e)

        # Verify caption was actually set
        time.sleep(2)
        try:
            editors = driver.find_elements(By.CSS_SELECTOR, '[contenteditable="true"]')
            for editor in editors:
                if editor.is_displayed():
                    current_text = editor.text.strip()
                    logger.info("Caption after set: '%s'", current_text[:60])
                    # If TikTok still shows filename, try one more time
                    if current_text and ('video_' in current_text or current_text == caption[:len(current_text)]):
                        if 'video_' in current_text:
                            logger.warning("Caption still shows filename, forcing re-set...")
                            from selenium.webdriver.common.action_chains import ActionChains
                            actions = ActionChains(driver)
                            actions.move_to_element(editor).click().perform()
                            time.sleep(0.3)
                            actions.key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).perform()
                            time.sleep(0.2)
                            actions.send_keys(Keys.DELETE).perform()
                            time.sleep(0.2)
                            actions.send_keys(caption).perform()
                            time.sleep(1)
                            logger.info("Caption force re-set: %s", caption[:50])
                    break
        except Exception as e:
            logger.warning("Caption verify error: %s", e)

        time.sleep(3)

        # Auto-click the Post button
        posted = False

        # Method 1: Find button by text "Post"
        try:
            post_button = WebDriverWait(driver, 30).until(
                EC.element_to_be_clickable(
                    (By.XPATH, '//button[contains(text(), "Post")]')
                )
            )
            post_button.click()
            posted = True
            logger.info("Post button clicked (text match)!")
        except Exception:
            pass

        # Method 2: Try finding any button with "post" in text
        if not posted:
            try:
                buttons = driver.find_elements(By.TAG_NAME, "button")
                for btn in buttons:
                    btn_text = btn.text.strip().lower()
                    if btn_text == "post" or btn_text == "publish":
                        btn.click()
                        posted = True
                        logger.info("Post button clicked (fallback)!")
                        break
            except Exception:
                pass

        # Method 3: Try clicking via JavaScript
        if not posted:
            try:
                driver.execute_script("""
                    var buttons = document.querySelectorAll('button');
                    for (var btn of buttons) {
                        var text = btn.innerText.trim().toLowerCase();
                        if (text === 'post' || text === 'publish') {
                            btn.click();
                            return true;
                        }
                    }
                    return false;
                """)
                posted = True
                logger.info("Post button clicked (JS)!")
            except Exception:
                pass

        if posted:
            print("[TIKTOK] Video posted successfully!")
            time.sleep(10)
            save_cookies(driver)
        else:
            logger.warning("Could not find Post button - video may not have been posted")

        # Wait before next upload
        time.sleep(10)
        _release_upload_lock()
        return posted

    except Exception as e:
        logger.error("Upload failed: %s", e)
        _release_upload_lock()
        return False


def upload_video_simple(video_path, description, hashtags=""):
    """Fallback: Just prepare video for manual upload."""
    info_path = video_path.replace(".mp4", "_upload_info.txt")
    with open(info_path, "w", encoding="utf-8") as f:
        f.write(f"Video: {video_path}\n")
        f.write(f"Caption: {description} {hashtags}\n")
        f.write(f"\nUpload manually at: https://www.tiktok.com/creator#/upload\n")

    print(f"[TIKTOK] Upload info saved: {info_path}")
    print(f"[TIKTOK] Upload manually at: https://www.tiktok.com/creator#/upload")
    return True


if __name__ == "__main__":
    print("TikTok Uploader - Test Mode")
    print("To test, run: python tiktok_uploader.py <video_path>")

    import sys
    if len(sys.argv) > 1:
        upload_video(sys.argv[1], "Test upload from AI Bot", "#test #fyp")
        close_shared_driver()
