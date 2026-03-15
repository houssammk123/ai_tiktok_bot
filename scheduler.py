"""Scheduler that runs 3 video generations + uploads per day."""
import os
import sys
import time
import logging
import schedule
import datetime

from config import POST_TIMES, VIDEOS_PER_DAY, OUTPUT_DIR, LOGS_DIR, YOUTUBE_UPLOAD_ENABLED
from content_generator import generate_content
from tts_generator import generate_audio
from video_creator import create_video
from mongodb_store import (
    get_used_count,
    log_upload,
    save_retry_queue,
    get_retry_queue,
    remove_from_retry_queue,
    increment_retry_attempt,
)

# Setup logging with UTF-8 support for Arabic text
os.makedirs(LOGS_DIR, exist_ok=True)
_file_handler = logging.FileHandler(os.path.join(LOGS_DIR, "bot.log"), encoding="utf-8")
_stream_handler = logging.StreamHandler(
    open(sys.stderr.fileno(), mode="w", encoding="utf-8", closefd=False)
)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[_file_handler, _stream_handler],
)
logger = logging.getLogger(__name__)


def create_and_upload_video():
    """Generate one video and upload it to TikTok + YouTube Shorts."""
    logger.info("=" * 50)
    logger.info("Starting video generation...")
    logger.info("Total unique texts in MongoDB: %d", get_used_count())

    try:
        # Step 1: Generate content (checked against MongoDB for uniqueness)
        content = generate_content()
        title = content.get("title", content.get("main_text", ""))
        logger.info("Content: [%s] %s", content["category"], title[:60])

        # Step 2: Generate audio
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        audio_filename = f"audio_video_{content['category']}_{ts}.mp3"
        language = content.get("language", "en")
        audio_path = generate_audio(content["tts_text"], audio_filename,
                                    language=language, category=content["category"])
        logger.info("Audio generated: %s", audio_filename)

        # Step 3: Create video with audio + cover image (now with Pexels backgrounds)
        video_filename = f"video_{content['category']}_{ts}.mp4"
        video_path, cover_path = create_video(content, video_filename, audio_path=audio_path)
        logger.info("Video created: %s", video_filename)
        logger.info("Cover image: %s", cover_path)

        description = f"{content['title']}: {content.get('tts_text', content.get('main_text', ''))[:100]}"

        # Step 4: Upload to TikTok
        tiktok_success = False
        try:
            from tiktok_uploader import upload_video
            tiktok_success = upload_video(video_path, description, content["hashtags"], cover_path=cover_path)
            if tiktok_success:
                logger.info("Video uploaded to TikTok!")
            else:
                logger.warning("TikTok auto-upload failed, saving for manual upload...")
                from tiktok_uploader import upload_video_simple
                upload_video_simple(video_path, description, content["hashtags"])
        except ImportError:
            logger.warning("Selenium not available. Video saved for manual upload.")
            from tiktok_uploader import upload_video_simple
            upload_video_simple(video_path, description, content["hashtags"])

        # Step 5: Upload to YouTube Shorts (skip if no cookies/login)
        youtube_success = False
        if YOUTUBE_UPLOAD_ENABLED:
            yt_cookies = os.path.join(os.path.dirname(os.path.abspath(__file__)), "youtube_cookies.json")
            if not os.path.exists(yt_cookies):
                logger.info("YouTube skipped (no login — run --login-yt first)")
            else:
                try:
                    from youtube_uploader import upload_to_youtube
                    yt_title = f"{content['title']} | {content.get('tts_text', content.get('main_text', ''))[:50]}"
                    youtube_success = upload_to_youtube(
                        video_path, yt_title, description,
                        hashtags=content["hashtags"], cover_path=cover_path,
                    )
                    if youtube_success:
                        logger.info("Video uploaded to YouTube Shorts!")
                    else:
                        logger.warning("YouTube upload failed")
                except ImportError:
                    logger.warning("YouTube uploader not available")
                except Exception as e:
                    logger.warning("YouTube upload error: %s", e)

        # Step 6: Log the upload result to MongoDB
        log_upload(content, tiktok_success, youtube_success, video_path=video_path)

        # Step 7: Handle retry queue or cleanup
        if not tiktok_success and not youtube_success:
            # Both uploads failed — queue for retry, keep files
            logger.warning("Both uploads failed. Adding to retry queue, keeping files.")
            save_retry_queue(content, video_path, cover_path, audio_path)
        else:
            # At least one upload succeeded — proceed with normal cleanup
            logger.info("Waiting 30 seconds before next action...")
            time.sleep(30)

            for f in [audio_path, video_path, cover_path]:
                try:
                    if f and os.path.exists(f):
                        os.remove(f)
                        logger.info("Cleaned up: %s", os.path.basename(f))
                except OSError as e:
                    logger.warning("Could not delete %s: %s", f, e)

            # Also remove any leftover _upload_info.txt
            info_txt = video_path.replace(".mp4", "_upload_info.txt")
            if os.path.exists(info_txt):
                try:
                    os.remove(info_txt)
                except OSError:
                    pass

            logger.info("Video pipeline complete! Output cleaned up.")

        return video_path

    except Exception as e:
        logger.error("Error in video pipeline: %s", e, exc_info=True)
        return None


def process_retry_queue():
    """Retry failed uploads from the retry queue."""
    logger.info("=" * 50)
    logger.info("Processing retry queue...")

    items = get_retry_queue(max_items=5)
    if not items:
        logger.info("Retry queue is empty.")
        return

    logger.info("Found %d item(s) in retry queue.", len(items))

    for item in items:
        doc_id = item["_id"]
        video_path = item.get("video_path")
        cover_path = item.get("cover_path")
        audio_path = item.get("audio_path")
        content = item.get("content", {})
        attempts = item.get("attempts", 0)

        logger.info(
            "Retrying item %s (attempts so far: %d, video: %s)",
            doc_id,
            attempts,
            os.path.basename(video_path) if video_path else "unknown",
        )

        # Skip if video file no longer exists
        if not video_path or not os.path.exists(video_path):
            logger.warning("Video file missing for retry item %s, skipping.", doc_id)
            continue

        # Increment attempt count
        increment_retry_attempt(doc_id)
        current_attempt = attempts + 1

        # Abandon after 3 attempts
        if current_attempt > 3:
            logger.warning("Item %s exceeded 3 retry attempts. Removing from queue.", doc_id)
            remove_from_retry_queue(doc_id)
            for f in [audio_path, video_path, cover_path]:
                try:
                    if f and os.path.exists(f):
                        os.remove(f)
                        logger.info("Deleted abandoned file: %s", os.path.basename(f))
                except OSError as e:
                    logger.warning("Could not delete %s: %s", f, e)
            continue

        description = f"{content.get('title', '')}: {content.get('tts_text', content.get('main_text', ''))[:100]}"
        hashtags = content.get("hashtags", "")

        # Retry TikTok upload
        tiktok_success = False
        try:
            from tiktok_uploader import upload_video
            tiktok_success = upload_video(video_path, description, hashtags, cover_path=cover_path)
            if tiktok_success:
                logger.info("Retry TikTok upload succeeded for item %s.", doc_id)
        except Exception as e:
            logger.warning("Retry TikTok upload error for item %s: %s", doc_id, e)

        # Retry YouTube upload
        youtube_success = False
        if YOUTUBE_UPLOAD_ENABLED:
            try:
                from youtube_uploader import upload_to_youtube
                yt_title = f"{content.get('title', '')} | {content.get('tts_text', content.get('main_text', ''))[:50]}"
                youtube_success = upload_to_youtube(
                    video_path, yt_title, description,
                    hashtags=hashtags, cover_path=cover_path,
                )
                if youtube_success:
                    logger.info("Retry YouTube upload succeeded for item %s.", doc_id)
            except Exception as e:
                logger.warning("Retry YouTube upload error for item %s: %s", doc_id, e)

        if tiktok_success or youtube_success:
            # At least one succeeded — log, remove from queue, and clean up files
            log_upload(content, tiktok_success, youtube_success, video_path=video_path)
            remove_from_retry_queue(doc_id)
            logger.info("Retry succeeded for item %s. Removing from queue and cleaning up.", doc_id)
            for f in [audio_path, video_path, cover_path]:
                try:
                    if f and os.path.exists(f):
                        os.remove(f)
                        logger.info("Cleaned up retry file: %s", os.path.basename(f))
                except OSError as e:
                    logger.warning("Could not delete retry file %s: %s", f, e)
        else:
            logger.warning(
                "Retry attempt %d failed for item %s. Will try again later.",
                current_attempt,
                doc_id,
            )


def run_scheduler():
    """Set up and run the daily scheduler."""
    logger.info("=" * 60)
    logger.info("AI TikTok Bot - Starting Scheduler")
    logger.info("Videos per day: %d", VIDEOS_PER_DAY)
    logger.info("Post times: %s", ", ".join(POST_TIMES))
    logger.info("=" * 60)

    # Schedule videos at configured times
    for post_time in POST_TIMES:
        schedule.every().day.at(post_time).do(create_and_upload_video)
        logger.info("Scheduled video at %s daily", post_time)

    # Schedule retry queue processing between post times
    schedule.every().day.at("10:30").do(process_retry_queue)
    logger.info("Scheduled retry queue processing at 10:30 daily")

    # Auto-refresh music library weekly (runs daily but only downloads when 7 days have passed)
    try:
        from music_downloader import auto_refresh_if_needed
        schedule.every().day.at("08:00").do(auto_refresh_if_needed)
        logger.info("Scheduled weekly music refresh check at 08:00 daily")
        # Also run once at startup
        auto_refresh_if_needed()
    except ImportError:
        pass

    logger.info("Scheduler running. Press Ctrl+C to stop.")
    logger.info("Next run: %s", schedule.next_run())

    while True:
        schedule.run_pending()
        time.sleep(30)  # Check every 30 seconds


if __name__ == "__main__":
    run_scheduler()
