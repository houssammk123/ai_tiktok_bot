"""Downloads trending royalty-free background music from Jamendo API.

Jamendo (jamendo.com) provides free music for non-commercial use under
Creative Commons licenses. Register free at https://devportal.jamendo.com/
to get a client_id, then set it in config.py or as JAMENDO_CLIENT_ID env var.

Usage:
    python music_downloader.py          -> Download trending tracks (all genres)
    python music_downloader.py ambient  -> Download tracks for a specific genre
    python music_downloader.py --list   -> List currently downloaded tracks
    python music_downloader.py --clear  -> Delete all downloaded tracks
"""
import os
import json
import logging
import hashlib
import requests
import datetime

logger = logging.getLogger(__name__)

JAMENDO_API = "https://api.jamendo.com/v3.0/tracks/"

# Moods / tags that work well as TikTok background music
# Each maps to Jamendo tag query strings
GENRE_TAGS = {
    "ambient":       "ambient+relaxing",
    "cinematic":     "cinematic+epic",
    "lofi":          "lofi+chill",
    "electronic":    "electronic+upbeat",
    "acoustic":      "acoustic+positive",
    "inspirational": "inspirational+motivational",
    "corporate":     "corporate+background",
    "happy":         "happy+positive+upbeat",
}


def _get_music_dir():
    """Return (and create if needed) the assets/music directory."""
    try:
        from config import ASSETS_DIR
    except ImportError:
        ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
    music_dir = os.path.join(ASSETS_DIR, "music")
    os.makedirs(music_dir, exist_ok=True)
    return music_dir


def _get_client_id():
    """Return Jamendo client_id from config or env."""
    try:
        from config import JAMENDO_CLIENT_ID
        if JAMENDO_CLIENT_ID:
            return JAMENDO_CLIENT_ID
    except ImportError:
        pass
    return os.environ.get("JAMENDO_CLIENT_ID", "")


def fetch_trending_tracks(genre="ambient", count=5, client_id=None):
    """Fetch trending track metadata from Jamendo for the given genre.

    Args:
        genre: One of the keys in GENRE_TAGS or a raw Jamendo tag string.
        count: Number of tracks to fetch (max 20 per call).
        client_id: Jamendo API client_id. Uses config value if None.

    Returns:
        List of track dicts from Jamendo, each containing at least:
        {id, name, artist_name, audiodownload, duration}
        Empty list on error.
    """
    cid = client_id or _get_client_id()
    if not cid:
        logger.error(
            "No Jamendo client_id configured. "
            "Register free at https://devportal.jamendo.com/ and set JAMENDO_CLIENT_ID."
        )
        return []

    tags = GENRE_TAGS.get(genre, genre)

    # Rotate through popularity sorting daily so we get different tracks each day
    sort_options = ["popularity_total", "popularity_month", "popularity_week", "releasedate"]
    sort_by = sort_options[datetime.date.today().toordinal() % len(sort_options)]

    params = {
        "client_id": cid,
        "format": "json",
        "limit": min(count, 20),
        "tags": tags,
        "orderby": sort_by,
        "audiodownload_allowed": "1",
        "include": "musicinfo",
        "audioformat": "mp31",   # ~128 kbps MP3
    }

    try:
        resp = requests.get(JAMENDO_API, params=params, timeout=15)
        if resp.status_code == 401:
            logger.error("Jamendo: invalid client_id.")
            return []
        resp.raise_for_status()
        data = resp.json()
        tracks = data.get("results", [])
        logger.info("Jamendo: fetched %d tracks for genre '%s' (sort=%s)", len(tracks), genre, sort_by)
        return tracks
    except Exception as e:
        logger.warning("Jamendo fetch failed (genre=%s): %s", genre, e)
        return []


def download_track(track, music_dir):
    """Download a single track and save it to music_dir.

    Skips download if the file already exists (identified by track ID).

    Args:
        track: Dict from Jamendo API result.
        music_dir: Directory to save the .mp3 file.

    Returns:
        (file_path, was_new) tuple. file_path is None on failure.
    """
    track_id = str(track.get("id", "unknown"))
    artist = track.get("artist_name", "Unknown").replace("/", "-")[:30]
    name = track.get("name", "track").replace("/", "-")[:40]
    filename = f"jamendo_{track_id}_{artist}_{name}.mp3"
    # Sanitize filename — remove chars that are problematic on Windows
    for ch in r'\:*?"<>|':
        filename = filename.replace(ch, "_")
    file_path = os.path.join(music_dir, filename)

    if os.path.exists(file_path):
        logger.debug("Track already downloaded: %s", filename)
        return file_path, False

    url = track.get("audiodownload") or track.get("audio")
    if not url:
        logger.warning("No download URL for track %s", track_id)
        return None, False

    try:
        print(f"  [MUSIC] Downloading: {name} — {artist}")
        resp = requests.get(url, timeout=60, stream=True)
        resp.raise_for_status()
        with open(file_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
        size_kb = os.path.getsize(file_path) // 1024
        print(f"  [MUSIC] Saved ({size_kb} KB): {filename}")
        return file_path, True
    except Exception as e:
        logger.warning("Failed to download track %s: %s", track_id, e)
        if os.path.exists(file_path):
            os.remove(file_path)
        return None, False


def enforce_track_limit(music_dir, max_tracks):
    """Remove oldest tracks if the library exceeds max_tracks.

    Keeps the most recently modified files.

    Args:
        music_dir: Path to the music directory.
        max_tracks: Maximum number of .mp3 files to keep.
    """
    mp3s = [
        os.path.join(music_dir, f)
        for f in os.listdir(music_dir)
        if f.lower().endswith(".mp3")
    ]
    if len(mp3s) <= max_tracks:
        return
    # Sort by modification time, oldest first
    mp3s.sort(key=os.path.getmtime)
    to_remove = mp3s[:len(mp3s) - max_tracks]
    for path in to_remove:
        try:
            os.remove(path)
            logger.info("Removed old track: %s", os.path.basename(path))
        except OSError as e:
            logger.warning("Could not remove %s: %s", path, e)


def download_trending_music(genres=None, tracks_per_genre=3, max_tracks=None):
    """Download trending royalty-free tracks for a set of genres.

    This is the main entry point used by the scheduler and CLI.

    Args:
        genres: List of genre strings (from GENRE_TAGS keys). Defaults to
                all genres from config (or GENRE_TAGS keys if config missing).
        tracks_per_genre: Number of tracks to fetch per genre.
        max_tracks: Max total tracks to keep in the folder (older ones pruned).

    Returns:
        (downloaded_count, skipped_count, failed_count) tuple.
    """
    music_dir = _get_music_dir()

    # Load config defaults
    if genres is None:
        try:
            from config import MUSIC_GENRES
            genres = MUSIC_GENRES
        except ImportError:
            genres = list(GENRE_TAGS.keys())

    if max_tracks is None:
        try:
            from config import MUSIC_MAX_TRACKS
            max_tracks = MUSIC_MAX_TRACKS
        except ImportError:
            max_tracks = 20

    client_id = _get_client_id()
    if not client_id:
        print(
            "[MUSIC] ERROR: No Jamendo client_id set.\n"
            "  1. Register free at https://devportal.jamendo.com/\n"
            "  2. Set JAMENDO_CLIENT_ID in config.py or as an environment variable.\n"
            "  Skipping music download."
        )
        return 0, 0, 0

    downloaded = skipped = failed = 0

    print(f"\n[MUSIC] Downloading trending tracks ({len(genres)} genres, {tracks_per_genre} each)...")
    for genre in genres:
        print(f"[MUSIC] Genre: {genre}")
        tracks = fetch_trending_tracks(genre, count=tracks_per_genre, client_id=client_id)
        for track in tracks:
            path, is_new = download_track(track, music_dir)
            if path is None:
                failed += 1
            elif is_new:
                downloaded += 1
            else:
                skipped += 1

    # Prune library if it exceeds the limit
    enforce_track_limit(music_dir, max_tracks)

    total = len([f for f in os.listdir(music_dir) if f.lower().endswith(".mp3")])
    print(f"\n[MUSIC] Done! Downloaded: {downloaded}, Skipped: {skipped}, Failed: {failed}")
    print(f"[MUSIC] Total tracks in library: {total}")
    return downloaded, skipped, failed


def list_tracks():
    """Print all currently downloaded tracks."""
    music_dir = _get_music_dir()
    mp3s = sorted(
        [f for f in os.listdir(music_dir) if f.lower().endswith(".mp3")]
    )
    if not mp3s:
        print("[MUSIC] No tracks downloaded yet. Run: python music_downloader.py")
        return
    print(f"\n[MUSIC] Library ({len(mp3s)} tracks in {music_dir}):")
    for i, f in enumerate(mp3s, 1):
        path = os.path.join(music_dir, f)
        size_kb = os.path.getsize(path) // 1024
        print(f"  {i:>3}. {f}  ({size_kb} KB)")


def clear_tracks():
    """Delete all downloaded tracks from the music directory."""
    music_dir = _get_music_dir()
    mp3s = [f for f in os.listdir(music_dir) if f.lower().endswith(".mp3")]
    if not mp3s:
        print("[MUSIC] Nothing to clear.")
        return
    for f in mp3s:
        os.remove(os.path.join(music_dir, f))
    print(f"[MUSIC] Cleared {len(mp3s)} tracks.")


def should_refresh_music():
    """Return True if the music library should be refreshed today.

    Checks a marker file — refreshes once per week.
    """
    music_dir = _get_music_dir()
    marker = os.path.join(music_dir, ".last_refresh")
    if not os.path.exists(marker):
        return True
    try:
        with open(marker) as f:
            last = datetime.date.fromisoformat(f.read().strip())
        return (datetime.date.today() - last).days >= 7
    except Exception:
        return True


def mark_refreshed():
    """Write today's date to the refresh marker file."""
    music_dir = _get_music_dir()
    marker = os.path.join(music_dir, ".last_refresh")
    try:
        with open(marker, "w") as f:
            f.write(datetime.date.today().isoformat())
    except Exception:
        pass


def auto_refresh_if_needed():
    """Download new music if the weekly refresh is due.

    Called by the scheduler. Does nothing if MUSIC_AUTO_REFRESH is False
    or no Jamendo client_id is configured.
    """
    try:
        from config import MUSIC_AUTO_REFRESH
        if not MUSIC_AUTO_REFRESH:
            return
    except ImportError:
        pass

    if not _get_client_id():
        return  # No API key, silently skip

    if should_refresh_music():
        logger.info("Music library refresh due — downloading trending tracks...")
        download_trending_music()
        mark_refreshed()
    else:
        logger.debug("Music library is up to date, skipping refresh.")


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg == "--list":
            list_tracks()
        elif arg == "--clear":
            confirm = input("Delete all downloaded music tracks? [y/N] ").strip().lower()
            if confirm == "y":
                clear_tracks()
        elif arg in GENRE_TAGS:
            download_trending_music(genres=[arg])
        else:
            print(f"Unknown argument: {arg}")
            print(f"Available genres: {', '.join(GENRE_TAGS.keys())}")
            print("Flags: --list, --clear")
    else:
        download_trending_music()
