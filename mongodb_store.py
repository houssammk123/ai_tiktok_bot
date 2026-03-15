"""MongoDB storage for tracking used content to avoid repeats."""
import os
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

_client = None
_db = None


def _get_db():
    """Get or create MongoDB connection."""
    global _client, _db
    if _db is not None:
        return _db

    try:
        from pymongo import MongoClient

        mongo_uri = os.environ.get("MONGODB_URI", "mongodb://localhost:27017")
        _client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        # Test connection
        _client.server_info()
        _db = _client["ai_tiktok_bot"]
        logger.info("Connected to MongoDB")
        return _db
    except Exception as e:
        logger.warning("MongoDB not available: %s", e)
        return None


def is_text_used(text):
    """Check if this text was already used in a previous video.

    Returns True if text was already used, False otherwise.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        # Normalize: strip quotes and whitespace
        clean = text.strip().strip('"').strip()
        result = db.used_content.find_one({"text_clean": clean})
        return result is not None
    except Exception as e:
        logger.warning("MongoDB check failed: %s", e)
        return False


def save_used_text(content):
    """Save content to MongoDB so it won't be reused.

    Args:
        content: dict with keys like category, main_text, title, etc.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        clean = content.get("tts_text", content.get("main_text", "")).strip().strip('"').strip()
        doc = {
            "text_clean": clean,
            "main_text": content.get("tts_text", content.get("main_text", "")),
            "category": content.get("category", ""),
            "title": content.get("title", ""),
            "language": content.get("language", "en"),
            "hashtags": content.get("hashtags", ""),
            "created_at": datetime.utcnow(),
        }
        db.used_content.insert_one(doc)
        logger.info("Saved content to MongoDB (category=%s, len=%d)", content.get("category", "?"), len(clean))
        return True
    except Exception as e:
        logger.warning("MongoDB save failed: %s", e)
        return False


def get_used_count():
    """Get total number of used content entries."""
    db = _get_db()
    if db is None:
        return 0
    try:
        return db.used_content.count_documents({})
    except Exception:
        return 0


def get_recent_texts(category=None, limit=20):
    """Get recently used texts to help avoid duplicates.

    Args:
        category: Optional category filter (e.g. 'arabic_quote', 'quote').
        limit: Max number of recent texts to return.

    Returns:
        List of text strings.
    """
    db = _get_db()
    if db is None:
        return []

    try:
        query = {}
        if category:
            query["category"] = category
        cursor = db.used_content.find(
            query, {"text_clean": 1, "_id": 0}
        ).sort("created_at", -1).limit(limit)
        return [doc["text_clean"] for doc in cursor if doc.get("text_clean")]
    except Exception as e:
        logger.warning("MongoDB fetch recent failed: %s", e)
        return []


def log_upload(content, tiktok_success, youtube_success, video_path=None):
    """Log an upload attempt to the upload_log collection.

    Args:
        content: dict with category, language, main_text, etc.
        tiktok_success: bool indicating TikTok upload result.
        youtube_success: bool indicating YouTube upload result.
        video_path: optional path to the video file (only basename is stored).
    """
    db = _get_db()
    if db is None:
        return False

    try:
        doc = {
            "category": content.get("category", ""),
            "language": content.get("language", "en"),
            "main_text": content.get("tts_text", content.get("main_text", ""))[:100],
            "tiktok_success": bool(tiktok_success),
            "youtube_success": bool(youtube_success),
            "video_path": os.path.basename(video_path) if video_path else None,
            "uploaded_at": datetime.utcnow(),
        }
        db.upload_log.insert_one(doc)
        logger.info(
            "Upload logged (category=%s, tiktok=%s, youtube=%s)",
            content.get("category", "?"),
            tiktok_success,
            youtube_success,
        )
        return True
    except Exception as e:
        logger.warning("MongoDB log_upload failed: %s", e)
        return False


def get_upload_stats():
    """Return a statistics dict from the upload_log and used_content collections.

    Returns:
        dict with keys: total_videos, tiktok_success, youtube_success,
        by_category, last_7_days, total_unique_texts.
        Returns zeros if DB is unavailable.
    """
    db = _get_db()
    if db is None:
        return {
            "total_videos": 0,
            "tiktok_success": 0,
            "youtube_success": 0,
            "by_category": {},
            "last_7_days": 0,
            "total_unique_texts": 0,
        }

    try:
        total_videos = db.upload_log.count_documents({})
        tiktok_success = db.upload_log.count_documents({"tiktok_success": True})
        youtube_success = db.upload_log.count_documents({"youtube_success": True})

        seven_days_ago = datetime.utcnow() - timedelta(days=7)
        last_7_days = db.upload_log.count_documents({"uploaded_at": {"$gte": seven_days_ago}})

        # Group used_content by category
        pipeline = [
            {"$group": {"_id": "$category", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
        ]
        by_category = {
            doc["_id"]: doc["count"]
            for doc in db.used_content.aggregate(pipeline)
            if doc.get("_id")
        }

        total_unique_texts = get_used_count()

        return {
            "total_videos": total_videos,
            "tiktok_success": tiktok_success,
            "youtube_success": youtube_success,
            "by_category": by_category,
            "last_7_days": last_7_days,
            "total_unique_texts": total_unique_texts,
        }
    except Exception as e:
        logger.warning("MongoDB get_upload_stats failed: %s", e)
        return {
            "total_videos": 0,
            "tiktok_success": 0,
            "youtube_success": 0,
            "by_category": {},
            "last_7_days": 0,
            "total_unique_texts": 0,
        }


def save_retry_queue(content, video_path, cover_path, audio_path):
    """Save a failed upload to the retry queue for later retry.

    Args:
        content: content dict for the video.
        video_path: path to the video file.
        cover_path: path to the cover image.
        audio_path: path to the audio file.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        doc = {
            "content": content,
            "video_path": video_path,
            "cover_path": cover_path,
            "audio_path": audio_path,
            "queued_at": datetime.utcnow(),
            "attempts": 0,
        }
        db.retry_queue.insert_one(doc)
        logger.info("Saved to retry queue: %s", os.path.basename(video_path) if video_path else "unknown")
        return True
    except Exception as e:
        logger.warning("MongoDB save_retry_queue failed: %s", e)
        return False


def get_retry_queue(max_items=5):
    """Return up to max_items documents from retry_queue, oldest first.

    Args:
        max_items: maximum number of items to return.

    Returns:
        List of retry queue documents (each includes _id for removal).
    """
    db = _get_db()
    if db is None:
        return []

    try:
        cursor = db.retry_queue.find({}).sort("queued_at", 1).limit(max_items)
        return list(cursor)
    except Exception as e:
        logger.warning("MongoDB get_retry_queue failed: %s", e)
        return []


def remove_from_retry_queue(doc_id):
    """Remove a document from retry_queue by its ObjectId.

    Args:
        doc_id: MongoDB ObjectId of the document to remove.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        db.retry_queue.delete_one({"_id": doc_id})
        logger.info("Removed from retry queue: %s", doc_id)
        return True
    except Exception as e:
        logger.warning("MongoDB remove_from_retry_queue failed: %s", e)
        return False


def increment_retry_attempt(doc_id):
    """Increment the attempts counter for a retry queue document.

    Args:
        doc_id: MongoDB ObjectId of the document to update.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        db.retry_queue.update_one({"_id": doc_id}, {"$inc": {"attempts": 1}})
        return True
    except Exception as e:
        logger.warning("MongoDB increment_retry_attempt failed: %s", e)
        return False


# ─── Video Analytics ─────────────────────────────────────────────


def save_video_analytics(video_data):
    """Upsert a video's analytics into the video_analytics collection.

    Args:
        video_data: dict with video_url, views, likes, comments, shares,
                    caption_snippet, matched_category, matched_language, scraped_at.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        db.video_analytics.update_one(
            {"video_url": video_data["video_url"]},
            {"$set": video_data},
            upsert=True,
        )
        logger.info(
            "Analytics saved: %s (%s views)",
            video_data.get("caption_snippet", "")[:40],
            video_data.get("views", 0),
        )
        return True
    except Exception as e:
        logger.warning("MongoDB save_video_analytics failed: %s", e)
        return False


def get_analytics_by_category():
    """Aggregate video_analytics by matched_category.

    Returns:
        List of dicts sorted by avg_views desc:
        [{_id, avg_views, avg_likes, avg_comments, avg_shares, total_videos}]
    """
    db = _get_db()
    if db is None:
        return []

    try:
        pipeline = [
            {"$match": {"matched_category": {"$nin": [None, ""]}}},
            {
                "$group": {
                    "_id": "$matched_category",
                    "avg_views": {"$avg": "$views"},
                    "avg_likes": {"$avg": "$likes"},
                    "avg_comments": {"$avg": "$comments"},
                    "avg_shares": {"$avg": "$shares"},
                    "total_videos": {"$sum": 1},
                }
            },
            {"$sort": {"avg_views": -1}},
        ]
        return list(db.video_analytics.aggregate(pipeline))
    except Exception as e:
        logger.warning("MongoDB get_analytics_by_category failed: %s", e)
        return []


def get_top_videos_by_views(limit=10):
    """Return the top N videos by view count.

    Args:
        limit: max videos to return.

    Returns:
        List of dicts with video_url, caption_snippet, matched_category,
        views, likes, comments, shares.
    """
    db = _get_db()
    if db is None:
        return []

    try:
        cursor = db.video_analytics.find(
            {},
            {
                "_id": 0,
                "video_url": 1,
                "caption_snippet": 1,
                "matched_category": 1,
                "views": 1,
                "likes": 1,
                "comments": 1,
                "shares": 1,
            },
        ).sort("views", -1).limit(limit)
        return list(cursor)
    except Exception as e:
        logger.warning("MongoDB get_top_videos_by_views failed: %s", e)
        return []


def get_engagement_rates():
    """Calculate engagement rate (likes+comments+shares)/views for each category.

    Returns:
        List of dicts sorted by engagement_rate desc:
        [{_id, engagement_rate, avg_views, avg_likes, avg_comments, avg_shares, total_videos}]
    """
    db = _get_db()
    if db is None:
        return []

    try:
        pipeline = [
            {"$match": {"matched_category": {"$nin": [None, ""]}, "views": {"$gt": 0}}},
            {
                "$group": {
                    "_id": "$matched_category",
                    "avg_views": {"$avg": "$views"},
                    "avg_likes": {"$avg": "$likes"},
                    "avg_comments": {"$avg": "$comments"},
                    "avg_shares": {"$avg": "$shares"},
                    "total_views": {"$sum": "$views"},
                    "total_likes": {"$sum": "$likes"},
                    "total_comments": {"$sum": "$comments"},
                    "total_shares": {"$sum": "$shares"},
                    "total_videos": {"$sum": 1},
                }
            },
            {
                "$addFields": {
                    "engagement_rate": {
                        "$cond": {
                            "if": {"$gt": ["$total_views", 0]},
                            "then": {
                                "$multiply": [
                                    {"$divide": [
                                        {"$add": ["$total_likes", "$total_comments", "$total_shares"]},
                                        "$total_views"
                                    ]},
                                    100
                                ]
                            },
                            "else": 0
                        }
                    }
                }
            },
            {"$sort": {"engagement_rate": -1}},
        ]
        return list(db.video_analytics.aggregate(pipeline))
    except Exception as e:
        logger.warning("MongoDB get_engagement_rates failed: %s", e)
        return []


def save_hashtag_performance(video_url, hashtags, views, likes):
    """Track hashtag performance for rotation optimization.

    Args:
        video_url: URL of the video.
        hashtags: space-separated string of hashtags used.
        views: view count of the video.
        likes: like count of the video.
    """
    db = _get_db()
    if db is None:
        return False

    try:
        tags = [t.strip() for t in hashtags.split() if t.startswith("#")]
        for tag in tags:
            db.hashtag_stats.update_one(
                {"hashtag": tag},
                {
                    "$inc": {"total_views": views, "total_likes": likes, "times_used": 1},
                    "$set": {"last_used": datetime.utcnow()},
                },
                upsert=True,
            )
        return True
    except Exception as e:
        logger.warning("MongoDB save_hashtag_performance failed: %s", e)
        return False


def get_top_hashtags(limit=20):
    """Return top-performing hashtags by average views per use.

    Returns:
        List of dicts: [{hashtag, avg_views, avg_likes, times_used}]
    """
    db = _get_db()
    if db is None:
        return []

    try:
        pipeline = [
            {"$match": {"times_used": {"$gte": 2}}},
            {
                "$addFields": {
                    "avg_views": {"$divide": ["$total_views", "$times_used"]},
                    "avg_likes": {"$divide": ["$total_likes", "$times_used"]},
                }
            },
            {"$sort": {"avg_views": -1}},
            {"$limit": limit},
            {"$project": {"_id": 0, "hashtag": 1, "avg_views": 1, "avg_likes": 1, "times_used": 1}},
        ]
        return list(db.hashtag_stats.aggregate(pipeline))
    except Exception as e:
        logger.warning("MongoDB get_top_hashtags failed: %s", e)
        return []


def get_follower_count():
    """Get the latest stored follower count.

    Returns:
        dict with follower_count and scraped_at, or None.
    """
    db = _get_db()
    if db is None:
        return None

    try:
        return db.follower_stats.find_one(
            {}, {"_id": 0}, sort=[("scraped_at", -1)]
        )
    except Exception:
        return None


def save_follower_count(count):
    """Save current follower count for milestone tracking."""
    db = _get_db()
    if db is None:
        return False

    try:
        db.follower_stats.insert_one({
            "follower_count": count,
            "scraped_at": datetime.utcnow(),
        })
        return True
    except Exception as e:
        logger.warning("MongoDB save_follower_count failed: %s", e)
        return False


def check_follower_milestone(current_count):
    """Check if a follower milestone was just crossed.

    Milestones: 100, 500, 1K, 2K, 5K, 10K, 25K, 50K, 100K, 500K, 1M

    Returns:
        The milestone number if just crossed, None otherwise.
    """
    MILESTONES = [100, 500, 1000, 2000, 5000, 10000, 25000, 50000, 100000, 500000, 1000000]

    prev = get_follower_count()
    prev_count = prev.get("follower_count", 0) if prev else 0

    for milestone in MILESTONES:
        if prev_count < milestone <= current_count:
            return milestone

    return None


def match_video_to_upload(caption_snippet):
    """Try to match a scraped video caption back to a used_content entry.

    Searches used_content.text_clean for a case-insensitive substring match
    using the first 40 characters of the caption.

    Args:
        caption_snippet: beginning of the video caption text.

    Returns:
        dict with 'category' and 'language' if matched, None otherwise.
    """
    import re

    db = _get_db()
    if db is None:
        return None

    try:
        raw = (caption_snippet or "").strip()
        if not raw:
            return None

        # TikTok captions are formatted as "Title: main_text #hashtags"
        # Try multiple parts to find a match
        candidates = [raw]
        # Strip after first colon (removes title prefix like "Psychology Says:")
        if ":" in raw:
            after_colon = raw.split(":", 1)[1].strip().strip('"').strip()
            if after_colon:
                candidates.insert(0, after_colon)

        for text in candidates:
            # Take first 30 chars, skip hashtags
            clean = text.split("#")[0].strip()[:30]
            if len(clean) < 5:
                continue
            pattern = re.escape(clean)
            doc = db.used_content.find_one(
                {"text_clean": {"$regex": pattern, "$options": "i"}},
                {"category": 1, "language": 1, "_id": 0},
            )
            if doc:
                return doc

        return None
    except Exception as e:
        logger.warning("MongoDB match_video_to_upload failed: %s", e)
        return None
