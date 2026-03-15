"""Screen Capture LIVE — generates fresh videos and plays them in a named window.

Uses a visible, named pygame window that TikTok LIVE Studio can detect
via "Window Share" (not Screen Share).

Usage:
    python main.py --screen-live

In TikTok LIVE Studio:
    1. Add source > Window Share
    2. Select "TikTok LIVE Player" from the window list
    3. Go LIVE!

Press ESC or close the window to stop.
"""
import os
import sys
import time
import signal
import logging
import threading
import queue
import ctypes

import numpy as np
import pygame
from moviepy import VideoFileClip

logger = logging.getLogger(__name__)

_stop_event = threading.Event()

# Window title — this is what TikTok LIVE Studio will show in "Window Share"
WINDOW_TITLE = "TikTok LIVE Player"

# Video dimensions (portrait TikTok format)
WIN_W = 1080 // 2  # 540px wide (half res so it fits on screen)
WIN_H = 1920 // 2  # 960px tall


def _generate_one_video():
    """Generate a single fresh video. Returns path or None."""
    try:
        import datetime
        from content_generator import generate_content
        from tts_generator import generate_audio
        from video_creator import create_video_fast

        content = generate_content()
        language = content.get("language", "en")
        cat = content.get("category", "unknown")

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        audio_filename = f"live_audio_{ts}.mp3"
        video_filename = f"live_{cat}_{ts}.mp4"

        audio_path = generate_audio(content["tts_text"], audio_filename, language=language)
        video_path, cover_path = create_video_fast(content, video_filename, audio_path=audio_path)

        if audio_path and os.path.exists(audio_path):
            try:
                os.remove(audio_path)
            except Exception:
                pass

        logger.info("[SCREEN-LIVE] Generated: %s", os.path.basename(video_path))
        return video_path

    except Exception as e:
        logger.error("[SCREEN-LIVE] Video generation failed: %s", e)
        return None


def _video_producer(video_queue):
    """Background thread: continuously generates videos."""
    video_count = 0
    while not _stop_event.is_set():
        if video_queue.qsize() >= 2:
            time.sleep(2)
            continue

        video_count += 1
        print(f"\n[SCREEN-LIVE] Generating video #{video_count}...")
        video_path = _generate_one_video()

        if video_path and os.path.exists(video_path):
            video_queue.put(video_path)
            print(f"[SCREEN-LIVE] Video #{video_count} ready: {os.path.basename(video_path)}")
        else:
            print(f"[SCREEN-LIVE] Video #{video_count} failed, retrying in 3s...")
            time.sleep(3)


def _play_video_pygame(video_path, screen, clock, video_queue):
    """Play a video in the pygame window, looping until the next video is ready.

    Returns (next_video_path, True) or (None, False) if user quit.
    """
    clip = None
    audio_tmp = None
    try:
        clip = VideoFileClip(video_path)
        fps = clip.fps or 30
        duration = clip.duration

        sw, sh = screen.get_size()
        vw, vh = clip.size
        scale = min(sw / vw, sh / vh)
        new_w = int(vw * scale)
        new_h = int(vh * scale)
        x_offset = (sw - new_w) // 2
        y_offset = (sh - new_h) // 2

        # Extract audio once
        if clip.audio is not None:
            audio_tmp = os.path.join(os.path.dirname(video_path), "_live_temp_audio.mp3")
            clip.audio.write_audiofile(audio_tmp, logger=None)

        frame_duration = 1.0 / fps
        loop_count = 0

        # Loop the video until a new video is ready in the queue
        while not _stop_event.is_set():
            loop_count += 1
            if loop_count == 1:
                print(f"[SCREEN-LIVE] Playing...")
            else:
                print(f"[SCREEN-LIVE] Looping video (#{loop_count}) — next not ready yet...")

            # Start audio
            if audio_tmp:
                pygame.mixer.music.load(audio_tmp)
                pygame.mixer.music.play()

            start_time = time.time()

            for t in np.arange(0, duration, frame_duration):
                if _stop_event.is_set():
                    pygame.mixer.music.stop()
                    return None, False

                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        _stop_event.set()
                        pygame.mixer.music.stop()
                        return None, False
                    if event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            _stop_event.set()
                            pygame.mixer.music.stop()
                            return None, False

                frame = clip.get_frame(t).astype(np.uint8)
                surf = pygame.surfarray.make_surface(frame.swapaxes(0, 1))

                if (new_w, new_h) != (vw, vh):
                    surf = pygame.transform.smoothscale(surf, (new_w, new_h))

                screen.fill((0, 0, 0))
                screen.blit(surf, (x_offset, y_offset))
                pygame.display.flip()

                elapsed = time.time() - start_time
                target = t + frame_duration
                if target > elapsed:
                    time.sleep(target - elapsed)

            pygame.mixer.music.stop()

            # Check if next video is ready
            if not video_queue.empty():
                next_video = video_queue.get_nowait()
                return next_video, True

            # Not ready — loop again

        return None, False

    except Exception as e:
        print(f"[SCREEN-LIVE] Playback error: {e}")
        return None, not _stop_event.is_set()

    finally:
        if clip:
            clip.close()
        if audio_tmp and os.path.exists(audio_tmp):
            try:
                pygame.mixer.music.unload()
                os.remove(audio_tmp)
            except Exception:
                pass


def start_screen_live():
    """Main entry: generate videos and play them in a capturable window."""

    def _signal_handler(sig, frame):
        print("\n\n[SCREEN-LIVE] Stopping...")
        _stop_event.set()

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    print("")
    print("  ==========================================")
    print(f"    TikTok LIVE — Window Capture Mode")
    print("  ==========================================")
    print(f"  A window named '{WINDOW_TITLE}' will open.")
    print("")
    print("  IN TIKTOK LIVE STUDIO:")
    print("    1. Add source > 'Window Share'")
    print(f"    2. Select '{WINDOW_TITLE}' from the list")
    print("    3. Go LIVE!")
    print("")
    print("  Press ESC or close the window to stop")
    print("  ==========================================")
    print("")

    # Start video producer thread
    video_q = queue.Queue()
    producer = threading.Thread(target=_video_producer, args=(video_q,), daemon=True)
    producer.start()

    print("[SCREEN-LIVE] Generating first video... (this takes ~30 seconds)")

    while video_q.empty() and not _stop_event.is_set():
        time.sleep(1)

    if _stop_event.is_set():
        return

    # Make this process DPI-aware on Windows so the window renders at correct size
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

    # Initialize pygame — WINDOWED mode with a title TikTok can detect
    os.environ["SDL_VIDEO_CENTERED"] = "1"  # center window on screen
    pygame.init()
    pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=4096)

    screen = pygame.display.set_mode((WIN_W, WIN_H))
    pygame.display.set_caption(WINDOW_TITLE)

    # Set window icon (optional, makes it easier to find)
    try:
        icon = pygame.Surface((32, 32))
        icon.fill((255, 0, 80))  # TikTok red
        pygame.display.set_icon(icon)
    except Exception:
        pass

    clock = pygame.time.Clock()

    # Black screen initially
    screen.fill((0, 0, 0))
    pygame.display.flip()

    # Get first video
    current_video = video_q.get()

    # Main playback loop
    videos_played = 0
    try:
        while not _stop_event.is_set() and current_video:
            videos_played += 1
            print(f"\n[SCREEN-LIVE] NOW PLAYING #{videos_played}: {os.path.basename(current_video)}")

            next_video, ok = _play_video_pygame(current_video, screen, clock, video_q)

            if not ok:
                break

            current_video = next_video

    finally:
        pygame.quit()

    print(f"\n[SCREEN-LIVE] Session complete. Played {videos_played} videos.")
    print("[SCREEN-LIVE] Generated videos are saved in output/")
