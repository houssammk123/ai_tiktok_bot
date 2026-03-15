"""TikTok LIVE streamer — generates fresh videos and streams them in real-time.

Continuously generates new videos on-the-fly and streams each one to
TikTok LIVE via FFmpeg RTMP. Never stops until you press Ctrl+C.

Flow:
  1. Open RTMP connection to TikTok LIVE
  2. Generate a fresh video (content + TTS + video render)
  3. Stream that video to the live
  4. While streaming, start generating the NEXT video
  5. When current video ends, seamlessly switch to the next one
  6. Repeat forever

How to get your TikTok LIVE stream key:
  1. Open TikTok app > Go Live
  2. Tap "Cast to PC/Mac" (or "PC/Console streaming")
  3. Copy the Server URL and Stream Key
  4. Set them in config.py or as environment variables

Usage:
    python main.py --live
"""
import os
import sys
import signal
import logging
import subprocess
import time
import threading
import queue

logger = logging.getLogger(__name__)

_stop_event = threading.Event()
_ffmpeg_proc = None


def _get_ffmpeg():
    """Return path to ffmpeg binary."""
    try:
        from moviepy.config import FFMPEG_BINARY
        return FFMPEG_BINARY
    except ImportError:
        return "ffmpeg"


def _generate_one_video():
    """Generate a single fresh video (content + TTS + render).

    Returns:
        Path to the generated .mp4 file, or None on failure.
    """
    try:
        import datetime
        from content_generator import generate_content
        from tts_generator import generate_audio
        from video_creator import create_video_fast
        from config import OUTPUT_DIR

        content = generate_content()
        language = content.get("language", "en")
        cat = content.get("category", "unknown")

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        audio_filename = f"live_audio_{ts}.mp3"
        video_filename = f"live_{cat}_{ts}.mp4"

        # Generate TTS audio
        audio_path = generate_audio(content["tts_text"], audio_filename, language=language)

        # Create video (fast mode for live)
        video_path, cover_path = create_video_fast(content, video_filename, audio_path=audio_path)

        # Cleanup audio (already embedded in video)
        if audio_path and os.path.exists(audio_path):
            try:
                os.remove(audio_path)
            except Exception:
                pass

        logger.info("[LIVE] Generated: %s", os.path.basename(video_path))
        return video_path

    except Exception as e:
        logger.error("[LIVE] Video generation failed: %s", e)
        return None


def _video_producer(video_queue, output_dir):
    """Background thread: continuously generates videos and puts them in the queue.

    Always keeps at least 1 video ready in the queue. Generates the next video
    while the current one is streaming.
    """
    video_count = 0
    while not _stop_event.is_set():
        # Don't generate too far ahead — keep max 2 in queue
        if video_queue.qsize() >= 2:
            time.sleep(2)
            continue

        video_count += 1
        print(f"\n[LIVE] Generating video #{video_count}...")
        video_path = _generate_one_video()

        if video_path and os.path.exists(video_path):
            video_queue.put(video_path)
            print(f"[LIVE] Video #{video_count} ready: {os.path.basename(video_path)}")
        else:
            print(f"[LIVE] Video #{video_count} failed, retrying in 3s...")
            time.sleep(3)


def _stream_video(ffmpeg, video_path, full_rtmp):
    """Stream a single video file to RTMP. Returns True on success."""
    global _ffmpeg_proc

    cmd = [
        ffmpeg, "-y",
        "-re",  # Read at native framerate (real-time playback speed)
        "-i", video_path,
        # Video: H.264 for RTMP compatibility
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-b:v", "2500k",
        "-maxrate", "2500k",
        "-bufsize", "5000k",
        "-pix_fmt", "yuv420p",
        "-g", "60",
        "-r", "30",
        "-s", "1080x1920",
        # Audio: AAC for RTMP
        "-c:a", "aac",
        "-b:a", "128k",
        "-ar", "44100",
        "-ac", "2",
        # Output
        "-f", "flv",
        full_rtmp,
    ]

    try:
        _ffmpeg_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # Wait for it to finish (video plays in real-time due to -re flag)
        while _ffmpeg_proc.poll() is None:
            if _stop_event.is_set():
                _ffmpeg_proc.terminate()
                return False
            time.sleep(0.5)

        returncode = _ffmpeg_proc.returncode
        if returncode != 0:
            stderr = _ffmpeg_proc.stderr.read().decode("utf-8", errors="replace")
            last_lines = stderr.strip().split("\n")[-3:]
            logger.warning("FFmpeg exit code %d: %s", returncode, "; ".join(last_lines))

            # Fatal errors — don't retry
            stderr_lower = stderr.lower()
            if any(x in stderr_lower for x in ["connection refused", "404", "unauthorized", "403"]):
                print("\n[LIVE] RTMP connection failed! Check your stream key.")
                _stop_event.set()
                return False

        return returncode == 0

    except FileNotFoundError:
        print("[LIVE] FFmpeg not found! Install it or check your PATH.")
        _stop_event.set()
        return False


def start_live(rtmp_url, stream_key, output_dir):
    """Start the live stream: generate videos and stream them in real-time.

    Args:
        rtmp_url: RTMP server URL.
        stream_key: TikTok stream key.
        output_dir: Directory to save generated videos.
    """
    global _ffmpeg_proc

    full_rtmp = rtmp_url.rstrip("/") + "/" + stream_key
    ffmpeg = _get_ffmpeg()

    # Signal handler for clean shutdown
    def _signal_handler(sig, frame):
        global _ffmpeg_proc
        print("\n\n[LIVE] Stopping stream...")
        _stop_event.set()
        if _ffmpeg_proc and _ffmpeg_proc.poll() is None:
            _ffmpeg_proc.terminate()
            try:
                _ffmpeg_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _ffmpeg_proc.kill()
        print("[LIVE] Stream ended. Generated videos are saved in output/")
        sys.exit(0)

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    # Video queue: producer thread generates, main thread streams
    video_queue = queue.Queue()

    # Start the producer thread (generates videos in background)
    producer = threading.Thread(
        target=_video_producer,
        args=(video_queue, output_dir),
        daemon=True,
    )
    producer.start()

    # Wait for first video to be ready
    print("[LIVE] Generating first video... (this takes ~30 seconds)")
    while video_queue.empty() and not _stop_event.is_set():
        time.sleep(1)

    if _stop_event.is_set():
        return

    # Main streaming loop
    videos_streamed = 0
    while not _stop_event.is_set():
        try:
            # Get next video (wait up to 60s for generator)
            video_path = video_queue.get(timeout=60)
        except queue.Empty:
            print("[LIVE] Waiting for next video to be generated...")
            continue

        videos_streamed += 1
        print(f"\n[LIVE] NOW STREAMING #{videos_streamed}: {os.path.basename(video_path)}")
        print(f"  (next video is being generated in background...)")

        success = _stream_video(ffmpeg, video_path, full_rtmp)

        if not success and _stop_event.is_set():
            break

        if not success:
            print("[LIVE] Stream error, retrying in 3 seconds...")
            time.sleep(3)

    print(f"\n[LIVE] Session complete. Streamed {videos_streamed} videos.")


def get_stream_config():
    """Read RTMP config from config.py or environment.

    Returns:
        (rtmp_url, stream_key) tuple, or (None, None) if not configured.
    """
    rtmp_url = os.environ.get("TIKTOK_RTMP_URL", "")
    stream_key = os.environ.get("TIKTOK_STREAM_KEY", "")

    if not rtmp_url:
        try:
            from config import TIKTOK_RTMP_URL
            rtmp_url = TIKTOK_RTMP_URL
        except (ImportError, AttributeError):
            pass

    if not stream_key:
        try:
            from config import TIKTOK_STREAM_KEY
            stream_key = TIKTOK_STREAM_KEY
        except (ImportError, AttributeError):
            pass

    return rtmp_url or None, stream_key or None
