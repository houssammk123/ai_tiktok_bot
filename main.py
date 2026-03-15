"""
AI TikTok & YouTube Video Bot - Main Entry Point
=================================================
Generates and posts 3 Arabic videos per day to TikTok + YouTube Shorts.

Usage:
    python main.py                        -> Run the daily scheduler (3 videos/day)
    python main.py --now                  -> Generate & upload 1 video immediately
    python main.py --now 3                -> Generate & upload 3 videos immediately
    python main.py --test                 -> Generate 1 test video (no upload)
    python main.py --login                -> Login to TikTok and save session
    python main.py --login-yt             -> Login to YouTube and save session
    python main.py --stats                -> Show upload statistics dashboard
    python main.py --preview              -> Generate a preview GIF (no upload)
    python main.py --dry-run              -> Show what would be posted (no video, no upload)
    python main.py --category <name>      -> Override category for --test, --now, --preview, --dry-run
    python main.py --analytics           -> Scrape TikTok profile and update video stats
    python main.py --best                -> Show best performing categories + top videos
    python main.py --update-music         -> Download trending music from Jamendo into assets/music/
    python main.py --update-music ambient -> Download a specific genre only
    python main.py --list-music           -> List all downloaded music tracks
    python main.py --live                 -> Start TikTok LIVE (generate & stream fresh videos)
    python main.py --screen-live          -> Fullscreen video loop (use with TikTok Screen Share)
"""
import sys
import os

# Ensure output directories exist
from config import OUTPUT_DIR, ASSETS_DIR, LOGS_DIR
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(ASSETS_DIR, exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)


def _get_category_arg():
    """Parse --category <name> from sys.argv if present. Returns the category string or None."""
    if "--category" in sys.argv:
        idx = sys.argv.index("--category")
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1]
    return None


def run_test(category=None):
    """Generate a single test video without uploading."""
    print("\n[*] Generating test video...")
    from content_generator import generate_content
    from tts_generator import generate_audio
    from video_creator import create_video

    content = generate_content(category=category) if category else generate_content()
    language = content.get("language", "en")
    title = content.get('title', content.get('main_text', ''))[:80]
    print(f"Content: [{content['category']}] ({language}) {title}...")

    audio_path = generate_audio(content["tts_text"], "test_audio.mp3",
                                language=language, category=content["category"])
    video_path, cover_path = create_video(content, "test_video.mp4", audio_path=audio_path)

    # Cleanup audio file (already embedded in video)
    if os.path.exists(audio_path):
        os.remove(audio_path)

    print(f"\n[OK] Test video saved: {video_path}")
    print(f"[OK] Cover image: {cover_path}")
    print("Open it to preview before running the bot!")


def run_now(count=1, category=None):
    """Generate and upload videos immediately."""
    print(f"\n[*] Generating {count} video(s) now...")
    from scheduler import create_and_upload_video

    for i in range(count):
        print(f"\n--- Video {i + 1}/{count} ---")
        result = create_and_upload_video()
        if result:
            print(f"[OK] Video {i + 1} done: {result}")
        else:
            print(f"[FAIL] Video {i + 1} failed")

    # Close the shared browser after all uploads are done
    try:
        from browser_helper import close_shared_driver
        close_shared_driver()
    except Exception:
        pass
    print(f"\n[DONE] All {count} videos processed!")


def run_login():
    """Open browser for TikTok login."""
    print("\n[*] Opening TikTok for login...")
    from browser_helper import create_driver
    from tiktok_uploader import login_manual, save_cookies

    driver = create_driver()
    if driver:
        login_manual(driver)
        driver.quit()
        print("[OK] Login saved! You can now run the bot.")
    else:
        print("[FAIL] Chrome/Selenium not found. Install with:")
        print("   pip install selenium webdriver-manager")


def run_login_youtube():
    """Open browser for YouTube login."""
    print("\n[*] Opening YouTube for login...")
    from youtube_uploader import login_youtube_manual
    login_youtube_manual()
    print("[OK] YouTube login saved! You can now run the bot.")


def run_scheduler():
    """Run the daily video scheduler."""
    from mongodb_store import get_used_count
    print("")
    print("  ==========================================")
    print("    AI TikTok & YouTube Video Bot v2.0")
    print("    Posting 3 videos/day to TikTok + YouTube")
    print("    Times: 09:00, 14:00, 20:00")
    print(f"    Unique texts in DB: {get_used_count()}")
    print("  ==========================================")
    print("")
    from scheduler import run_scheduler as start
    start()


def run_stats():
    """Print a formatted statistics dashboard from MongoDB."""
    from mongodb_store import get_upload_stats
    stats = get_upload_stats()

    print("")
    print("  ==========================================")
    print("    AI TikTok Bot - Statistics Dashboard")
    print("  ==========================================")
    print(f"    Total videos generated : {stats['total_videos']}")
    print(f"    TikTok uploads success  : {stats['tiktok_success']}")
    print(f"    YouTube uploads success : {stats['youtube_success']}")
    print(f"    Last 7 days             : {stats['last_7_days']}")
    print(f"    Total unique texts      : {stats['total_unique_texts']}")
    print("")
    print("    By category:")
    by_category = stats.get("by_category", {})
    if by_category:
        for cat, count in by_category.items():
            print(f"      {cat:<20} : {count}")
    else:
        print("      (no data)")
    print("  ==========================================")
    print("")


def run_preview(category=None):
    """Generate a preview GIF without uploading."""
    print("\n[*] Generating preview GIF...")
    from content_generator import generate_content
    from tts_generator import generate_audio
    from video_creator import create_preview_gif

    content = generate_content(category=category) if category else generate_content()
    language = content.get("language", "en")
    title = content.get('title', content.get('main_text', ''))[:80]
    print(f"Content: [{content['category']}] ({language}) {title}...")

    audio_path = generate_audio(content["tts_text"], "preview_audio.mp3",
                                language=language, category=content["category"])

    gif_path = create_preview_gif(content, audio_path)

    # Remove temp audio file
    if audio_path and os.path.exists(audio_path):
        os.remove(audio_path)

    if gif_path:
        print(f"\n[OK] Preview GIF saved: {gif_path}")
        print("Open it to preview the video style before running the bot!")
    else:
        print("\n[FAIL] Preview GIF generation failed.")


def run_update_music(genre=None):
    """Download trending royalty-free music from Jamendo."""
    from music_downloader import download_trending_music, list_tracks
    if genre:
        print(f"\n[*] Downloading trending music (genre: {genre})...")
        download_trending_music(genres=[genre])
    else:
        print("\n[*] Downloading trending music (all genres)...")
        download_trending_music()
    print("\n--- Current music library ---")
    list_tracks()


def run_list_music():
    """List all downloaded music tracks."""
    from music_downloader import list_tracks
    list_tracks()


def _format_count(n):
    """Format a number like 1200 -> '1.2K', 3500000 -> '3.5M'."""
    if not n or n < 0:
        return "0"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(int(n))


def run_analytics():
    """Scrape TikTok profile videos and update analytics in MongoDB."""
    print("\n[*] Scraping TikTok profile for analytics...")
    from tiktok_analytics import update_analytics
    results = update_analytics()
    if results:
        print(f"\n[OK] Updated analytics for {len(results)} videos")
    else:
        print("\n[WARN] No videos found or scraping failed")
    try:
        from browser_helper import close_shared_driver
        close_shared_driver()
    except Exception:
        pass


def run_best():
    """Show best performing categories, engagement rates, top videos, and hashtags."""
    from mongodb_store import (
        get_analytics_by_category, get_top_videos_by_views,
        get_engagement_rates, get_top_hashtags, get_follower_count,
    )

    categories = get_analytics_by_category()
    top_videos = get_top_videos_by_views(limit=5)
    engagement = get_engagement_rates()
    top_hashtags = get_top_hashtags(limit=10)
    follower_data = get_follower_count()

    print("")
    print("  ==========================================")
    if follower_data:
        fc = follower_data.get("follower_count", 0)
        print(f"    Followers: {_format_count(fc)}")
        print("  ──────────────────────────────────────────")
    print("    Best Performing Categories (by avg views)")
    print("  ==========================================")
    if categories:
        for i, cat in enumerate(categories, 1):
            name = cat.get("_id") or "unmatched"
            avg_v = cat.get("avg_views", 0)
            avg_l = cat.get("avg_likes", 0)
            total = cat.get("total_videos", 0)
            print(f"    {i}. {name:<20} : avg {_format_count(avg_v)} views | {_format_count(avg_l)} likes | {total} videos")
    else:
        print("    (no data - run --analytics first)")

    # Engagement rates
    print("")
    print("  ──────────────────────────────────────────")
    print("    Engagement Rate (likes+comments+shares)/views")
    print("  ──────────────────────────────────────────")
    if engagement:
        for i, cat in enumerate(engagement, 1):
            name = cat.get("_id") or "unmatched"
            rate = cat.get("engagement_rate", 0)
            total = cat.get("total_videos", 0)
            print(f"    {i}. {name:<20} : {rate:.1f}% engagement | {total} videos")
    else:
        print("    (no data)")

    # Top videos
    print("")
    print("  ──────────────────────────────────────────")
    print("    Top 5 Videos:")
    print("  ──────────────────────────────────────────")
    if top_videos:
        for i, vid in enumerate(top_videos, 1):
            snippet = vid.get("caption_snippet", "")[:50]
            cat = vid.get("matched_category", "?")
            views = vid.get("views", 0)
            likes = vid.get("likes", 0)
            print(f"    {i}. \"{snippet}...\" ({cat})")
            print(f"       {_format_count(views)} views | {_format_count(likes)} likes")
    else:
        print("    (no data - run --analytics first)")

    # Top hashtags
    if top_hashtags:
        print("")
        print("  ──────────────────────────────────────────")
        print("    Top Hashtags (by avg views):")
        print("  ──────────────────────────────────────────")
        for i, h in enumerate(top_hashtags, 1):
            tag = h.get("hashtag", "?")
            avg_v = h.get("avg_views", 0)
            used = h.get("times_used", 0)
            print(f"    {i}. {tag:<25} : avg {_format_count(avg_v)} views | used {used}x")

    print("  ==========================================")
    print("")


def run_screen_live():
    """Start fullscreen video loop for TikTok Screen Share LIVE."""
    from screen_live import start_screen_live
    start_screen_live()


def run_live():
    """Start TikTok LIVE — generates fresh videos and streams them in real-time."""
    from tiktok_live import start_live, get_stream_config

    rtmp_url, stream_key = get_stream_config()

    # If not configured, ask the user interactively
    if not rtmp_url:
        print("\n[LIVE] TikTok LIVE Setup")
        print("  1. Open TikTok app > Go Live > Cast to PC")
        print("  2. Copy the Server URL and Stream Key\n")
        rtmp_url = input("  Enter RTMP Server URL: ").strip()
    if not stream_key:
        stream_key = input("  Enter Stream Key: ").strip()

    if not rtmp_url or not stream_key:
        print("\n[FAIL] RTMP URL and Stream Key are required!")
        print("  Set them in config.py or as environment variables:")
        print("    TIKTOK_RTMP_URL=rtmp://push.tiktok.com/live/")
        print("    TIKTOK_STREAM_KEY=your_key_here")
        return

    print("")
    print("  ==========================================")
    print("    TikTok LIVE Stream (Real-Time)")
    print("  ==========================================")
    print(f"    Server : {rtmp_url}")
    print(f"    Key    : {stream_key[:8]}...{stream_key[-4:]}" if len(stream_key) > 12 else f"    Key    : {stream_key}")
    print("    Mode   : Generate & stream fresh videos")
    print("    Press Ctrl+C to stop")
    print("  ==========================================")
    print("")

    start_live(
        rtmp_url=rtmp_url,
        stream_key=stream_key,
        output_dir=OUTPUT_DIR,
    )


def run_dry_run(category=None):
    """Show what would be posted without generating audio/video or uploading."""
    print("\n[DRY RUN] Generating content preview (no video, no upload)...")
    from content_generator import generate_content

    content = generate_content(category=category) if category else generate_content()

    print("")
    print("  ==========================================")
    print("    DRY RUN - What would be posted:")
    print("  ==========================================")
    print(f"    Category  : {content.get('category', 'N/A')}")
    print(f"    Language  : {content.get('language', 'en')}")
    print(f"    Title     : {content.get('title', 'N/A')}")
    segments = content.get('segments', [])
    if segments:
        print(f"    Segments  : {len(segments)} slides")
        for i, seg in enumerate(segments, 1):
            print(f"      {i}. {seg.get('text', '')}")
    else:
        print(f"    Text      : {content.get('main_text', 'N/A')}")
    print(f"    Hashtags  : {content.get('hashtags', 'N/A')}")
    print("  ==========================================")
    print("  DRY RUN - no video created, no upload")
    print("")


def main():
    category = _get_category_arg()

    if len(sys.argv) < 2:
        run_scheduler()
    elif sys.argv[1] == "--test":
        run_test(category=category)
    elif sys.argv[1] == "--now":
        # --now may be followed by a count integer; skip it if it's --category
        raw_count = sys.argv[2] if len(sys.argv) > 2 else None
        if raw_count and raw_count not in ("--category",) and not raw_count.startswith("--"):
            try:
                count = int(raw_count)
            except ValueError:
                count = 1
        else:
            count = 1
        run_now(count=count, category=category)
    elif sys.argv[1] == "--login":
        run_login()
    elif sys.argv[1] == "--login-yt":
        run_login_youtube()
    elif sys.argv[1] == "--stats":
        run_stats()
    elif sys.argv[1] == "--preview":
        run_preview(category=category)
    elif sys.argv[1] == "--dry-run":
        run_dry_run(category=category)
    elif sys.argv[1] == "--category":
        # --category used as the primary flag (no action specified): show dry-run
        run_dry_run(category=category)
    elif sys.argv[1] == "--analytics":
        run_analytics()
    elif sys.argv[1] == "--best":
        run_best()
    elif sys.argv[1] == "--update-music":
        genre = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None
        run_update_music(genre=genre)
    elif sys.argv[1] == "--list-music":
        run_list_music()
    elif sys.argv[1] == "--live":
        run_live()
    elif sys.argv[1] == "--screen-live":
        run_screen_live()
    elif sys.argv[1] == "--help":
        print(__doc__)
    else:
        print(f"Unknown option: {sys.argv[1]}")
        print(__doc__)


if __name__ == "__main__":
    main()
