"""TikTok profile analytics scraper using Selenium.

Scrapes your TikTok profile to collect view counts, likes, comments,
and shares for each video. Matches videos back to upload_log by caption
text and stores analytics in MongoDB for performance tracking.

Usage:
    python tiktok_analytics.py            -> Scrape profile and update analytics
    python tiktok_analytics.py --best     -> Show best performing categories
"""
import os
import re
import time
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# ─── Count parsing ───────────────────────────────────────────────


def _parse_count(text):
    """Parse TikTok shorthand counts like '1.2K', '3.5M', '500'.

    Args:
        text: string like "1.2K", "3.5M", "500", or None.

    Returns:
        Integer count, or 0 on failure.
    """
    if not text:
        return 0
    text = text.strip().upper().replace(",", "")
    try:
        if text.endswith("M"):
            return int(float(text[:-1]) * 1_000_000)
        if text.endswith("K"):
            return int(float(text[:-1]) * 1_000)
        if text.endswith("B"):
            return int(float(text[:-1]) * 1_000_000_000)
        return int(float(text))
    except (ValueError, TypeError):
        return 0


# ─── Profile scraper ────────────────────────────────────────────


def scrape_profile_videos(username=None, max_videos=30):
    """Scrape video stats from a TikTok profile page.

    Uses the shared Selenium browser (already logged in) to visit the
    profile and extract view counts from the video grid, then visits
    individual video pages for detailed stats.

    Args:
        username: TikTok username without @. Defaults to config WATERMARK_TEXT.
        max_videos: maximum number of videos to scrape.

    Returns:
        List of dicts with: video_url, views, likes, comments, shares,
        caption, scraped_at.  Empty list on failure.
    """
    from browser_helper import get_shared_driver

    if username is None:
        try:
            from config import TIKTOK_USERNAME
            username = TIKTOK_USERNAME
        except ImportError:
            username = "mindfueldaily013"

    driver = get_shared_driver()
    if not driver:
        logger.error("Could not get browser driver")
        return []

    profile_url = f"https://www.tiktok.com/@{username}"
    logger.info("Scraping profile: %s", profile_url)

    try:
        driver.get(profile_url)
        time.sleep(5)

        # Dismiss any popups (cookie banner, login prompt, etc.)
        _dismiss_popups(driver)
        time.sleep(2)

        # Scrape follower count from profile header
        _scrape_follower_count(driver)

        # Scroll down to load more videos
        video_data = []
        last_count = 0
        scroll_attempts = 0

        while scroll_attempts < 10 and len(video_data) < max_videos:
            # Extract video links and view counts from the grid
            video_data = _extract_grid_videos(driver)
            logger.info("Found %d videos so far", len(video_data))

            if len(video_data) >= max_videos:
                break
            if len(video_data) == last_count:
                scroll_attempts += 1
            else:
                scroll_attempts = 0
            last_count = len(video_data)

            # Scroll down
            driver.execute_script("window.scrollBy(0, 800);")
            time.sleep(2)

        # Trim to max
        video_data = video_data[:max_videos]
        logger.info("Grid scrape done: %d videos", len(video_data))

        # Now visit each video page for detailed stats (likes, comments, shares)
        for i, vid in enumerate(video_data):
            try:
                _scrape_video_detail(driver, vid)
                logger.info(
                    "  [%d/%d] %s views, %s likes - %s",
                    i + 1, len(video_data),
                    vid.get("views", 0), vid.get("likes", 0),
                    vid.get("caption", "")[:40],
                )
            except Exception as e:
                logger.warning("Failed to scrape detail for video %d: %s", i + 1, e)
            time.sleep(2)  # Be polite between requests

        return video_data

    except Exception as e:
        logger.error("Profile scrape failed: %s", e)
        return []


def _scrape_follower_count(driver):
    """Scrape follower count from profile page and save/check milestones."""
    try:
        count_text = driver.execute_script("""
            var el = document.querySelector('[data-e2e="followers-count"]');
            return el ? el.innerText.trim() : '';
        """)
        if count_text:
            count = _parse_count(count_text)
            if count > 0:
                from mongodb_store import save_follower_count, check_follower_milestone
                milestone = check_follower_milestone(count)
                save_follower_count(count)
                if milestone:
                    logger.info("MILESTONE REACHED: %d followers!", milestone)
                else:
                    logger.info("Current followers: %d", count)
    except Exception as e:
        logger.warning("Follower count scrape failed: %s", e)


def _dismiss_popups(driver):
    """Try to dismiss common TikTok popups."""
    try:
        driver.execute_script("""
            var btns = document.querySelectorAll('button');
            for (var b of btns) {
                var t = (b.innerText || '').trim().toLowerCase();
                if (t === 'accept all' || t === 'accept' || t === 'got it'
                    || t === 'decline' || t === 'not now' || t === 'skip'
                    || t === 'dismiss') {
                    if (b.offsetParent !== null) b.click();
                }
            }
        """)
    except Exception:
        pass


def _extract_grid_videos(driver):
    """Extract video URLs and view counts from the profile video grid.

    Returns:
        List of dicts with video_url and views (from grid thumbnail).
    """
    videos = []
    seen_urls = set()

    try:
        # TikTok profile grid: each video is in a div with a link and view count
        items = driver.execute_script("""
            var results = [];
            // Method 1: Standard video card items
            var links = document.querySelectorAll('a[href*="/video/"]');
            for (var a of links) {
                var href = a.href;
                if (!href || results.some(r => r.url === href)) continue;

                // Find view count - usually in a strong or span near the link
                var viewText = '';
                var viewEl = a.querySelector('strong');
                if (viewEl) viewText = viewEl.innerText;
                if (!viewText) {
                    var spans = a.querySelectorAll('span');
                    for (var s of spans) {
                        var t = s.innerText.trim();
                        if (t && /^[\\d.]+[KMB]?$/i.test(t)) {
                            viewText = t;
                            break;
                        }
                    }
                }
                // Also check parent container
                if (!viewText) {
                    var parent = a.closest('[class*="video"]') || a.parentElement;
                    if (parent) {
                        var strong = parent.querySelector('strong');
                        if (strong) viewText = strong.innerText;
                    }
                }

                results.push({url: href, views: viewText || '0'});
            }
            return results;
        """)

        for item in (items or []):
            url = item.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                videos.append({
                    "video_url": url,
                    "views": _parse_count(item.get("views", "0")),
                    "likes": 0,
                    "comments": 0,
                    "shares": 0,
                    "caption": "",
                    "scraped_at": datetime.utcnow(),
                })

    except Exception as e:
        logger.warning("Grid extraction failed: %s", e)

    return videos


def _scrape_video_detail(driver, video_dict):
    """Visit a single video page and update the dict with detailed stats.

    Modifies video_dict in place, adding likes, comments, shares, caption.
    """
    url = video_dict.get("video_url", "")
    if not url:
        return

    driver.get(url)
    time.sleep(4)
    _dismiss_popups(driver)
    time.sleep(1)

    try:
        stats = driver.execute_script("""
            var result = {likes: '', comments: '', shares: '', caption: '', views: '', debug: []};

            // Dump all data-e2e elements for debugging
            var allE2E = document.querySelectorAll('[data-e2e]');
            for (var el of allE2E) {
                var attr = el.getAttribute('data-e2e');
                var txt = (el.innerText || '').trim().substring(0, 50);
                if (attr && txt) result.debug.push(attr + '=' + txt);
            }

            // Method 1: TikTok data-e2e specific attributes
            // like-count, comment-count, share-count, undefined-count (saves/bookmarks)
            var likeEl = document.querySelector('[data-e2e="like-count"]');
            var commentEl = document.querySelector('[data-e2e="comment-count"]');
            var shareEl = document.querySelector('[data-e2e="share-count"]');
            if (likeEl) result.likes = likeEl.innerText.trim();
            if (commentEl) result.comments = commentEl.innerText.trim();
            if (shareEl) result.shares = shareEl.innerText.trim();

            // Method 2: Browse mode uses browse- prefix
            if (!result.likes) {
                var bLike = document.querySelector('[data-e2e="browse-like-count"]');
                var bComment = document.querySelector('[data-e2e="browse-comment-count"]');
                var bShare = document.querySelector('[data-e2e="browse-share-count"]');
                if (bLike) result.likes = bLike.innerText.trim();
                if (bComment) result.comments = bComment.innerText.trim();
                if (bShare) result.shares = bShare.innerText.trim();
            }

            // Method 3: Scan strong tags with data-e2e
            if (!result.likes) {
                var strongs = document.querySelectorAll('strong[data-e2e]');
                for (var s of strongs) {
                    var attr = s.getAttribute('data-e2e') || '';
                    var val = s.innerText.trim();
                    if (attr.includes('like')) result.likes = val;
                    else if (attr.includes('comment')) result.comments = val;
                    else if (attr.includes('share') || attr.includes('forward')) result.shares = val;
                }
            }

            // Get caption/description
            var descEl = document.querySelector('[data-e2e="browse-video-desc"], [data-e2e="video-desc"]');
            if (descEl) {
                result.caption = descEl.innerText.trim().substring(0, 200);
            }
            if (!result.caption) {
                var h1 = document.querySelector('h1');
                if (h1) result.caption = h1.innerText.trim().substring(0, 200);
            }

            // Get view count from video page
            var viewEl = document.querySelector('[data-e2e="video-views"], [data-e2e="browse-video-views"]');
            if (viewEl) result.views = viewEl.innerText.trim();

            return result;
        """)

        if stats:
            # Log debug info to help diagnose mis-reads
            debug = stats.get("debug", [])
            if debug:
                logger.info("  data-e2e dump: %s", "; ".join(debug[:15]))
            logger.info("  raw stats: likes=%s comments=%s shares=%s views=%s",
                        stats.get("likes"), stats.get("comments"),
                        stats.get("shares"), stats.get("views"))

            if stats.get("likes"):
                video_dict["likes"] = _parse_count(stats["likes"])
            if stats.get("comments"):
                video_dict["comments"] = _parse_count(stats["comments"])
            if stats.get("shares"):
                video_dict["shares"] = _parse_count(stats["shares"])
            if stats.get("caption"):
                video_dict["caption"] = stats["caption"]
            # Update views if the detail page has a more accurate count
            if stats.get("views"):
                detail_views = _parse_count(stats["views"])
                if detail_views > 0:
                    video_dict["views"] = detail_views

    except Exception as e:
        logger.warning("Detail scrape failed for %s: %s", url[:60], e)


# ─── Analytics update ────────────────────────────────────────────


def update_analytics(username=None, max_videos=30):
    """Scrape profile and save/update analytics in MongoDB.

    For each video, tries to match it to a previous upload by caption text,
    then stores category-tagged analytics.

    Args:
        username: TikTok username (without @).
        max_videos: max videos to scrape.

    Returns:
        List of saved video_data dicts, or empty list on failure.
    """
    from mongodb_store import save_video_analytics, match_video_to_upload, save_hashtag_performance

    videos = scrape_profile_videos(username=username, max_videos=max_videos)
    if not videos:
        logger.warning("No videos scraped")
        return []

    saved = []
    for vid in videos:
        caption = vid.get("caption", "")

        # Try to match this video to our upload history
        matched_category = None
        matched_language = None
        match = match_video_to_upload(caption)
        if match:
            matched_category = match.get("category")
            matched_language = match.get("language")

        analytics_doc = {
            "video_url": vid["video_url"],
            "views": vid.get("views", 0),
            "likes": vid.get("likes", 0),
            "comments": vid.get("comments", 0),
            "shares": vid.get("shares", 0),
            "caption_snippet": caption[:100],
            "matched_category": matched_category,
            "matched_language": matched_language,
            "scraped_at": datetime.utcnow(),
        }

        if save_video_analytics(analytics_doc):
            saved.append(analytics_doc)
            # Track hashtag performance if caption has hashtags
            hashtags_in_caption = " ".join(
                w for w in caption.split() if w.startswith("#")
            )
            if hashtags_in_caption:
                save_hashtag_performance(
                    vid["video_url"], hashtags_in_caption,
                    vid.get("views", 0), vid.get("likes", 0),
                )

    logger.info("Analytics updated: %d/%d videos saved", len(saved), len(videos))
    return saved


# ─── CLI ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    if "--best" in sys.argv:
        from mongodb_store import get_analytics_by_category, get_top_videos_by_views

        categories = get_analytics_by_category()
        top_videos = get_top_videos_by_views(limit=5)

        print("\n  Best Performing Categories (by avg views)")
        print("  " + "=" * 44)
        if categories:
            for i, cat in enumerate(categories, 1):
                name = cat.get("_id", "unknown")
                avg_v = cat.get("avg_views", 0)
                avg_l = cat.get("avg_likes", 0)
                total = cat.get("total_videos", 0)
                print(f"    {i}. {name:<20} : avg {avg_v:,.0f} views | {avg_l:,.0f} likes | {total} videos")
        else:
            print("    (no data - run without --best first to scrape)")

        print(f"\n  Top {len(top_videos)} Videos:")
        print("  " + "-" * 44)
        if top_videos:
            for i, vid in enumerate(top_videos, 1):
                snippet = vid.get("caption_snippet", "")[:50]
                cat = vid.get("matched_category", "?")
                views = vid.get("views", 0)
                likes = vid.get("likes", 0)
                print(f"    {i}. \"{snippet}...\" ({cat})")
                print(f"       {views:,} views | {likes:,} likes")
        else:
            print("    (no data)")
        print("")
    else:
        results = update_analytics()
        if results:
            print(f"\n[OK] Scraped and saved analytics for {len(results)} videos")
        else:
            print("\n[WARN] No videos found or scraping failed")

        try:
            from browser_helper import close_shared_driver
            close_shared_driver()
        except Exception:
            pass
