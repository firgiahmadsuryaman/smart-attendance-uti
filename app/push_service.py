"""Optional Web Push delivery. In-app notifications work even without Web Push configured."""
from __future__ import annotations

import json
import os
from flask import current_app
from .extensions import db
from .models import PushSubscription


def send_web_push(user_id: int, title: str, body: str, target_url: str = "/") -> int:
    private_key = (os.getenv("VAPID_PRIVATE_KEY") or "").strip()
    claims_subject = (os.getenv("VAPID_CLAIMS_EMAIL") or "").strip()
    if not private_key or not claims_subject:
        return 0

    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        current_app.logger.info("Web Push belum aktif: pasang requirements-push.txt untuk mengirim push di luar aplikasi.")
        return 0

    subscriptions = PushSubscription.query.filter_by(user_id=user_id).all()
    sent = 0
    removed = False
    payload = json.dumps({
        "title": title[:140],
        "body": body[:400],
        "url": target_url if target_url.startswith("/") and not target_url.startswith("//") else "/",
        "tag": "smart-attendance-notification",
    }, ensure_ascii=False)

    for subscription in subscriptions:
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
                },
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": claims_subject},
                ttl=3600,
                timeout=8,
            )
            sent += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            current_app.logger.warning("Web Push gagal untuk subscription %s (HTTP %s).", subscription.id, status_code)
            if status_code in (404, 410):
                db.session.delete(subscription)
                removed = True
        except Exception:
            current_app.logger.exception("Web Push gagal untuk subscription %s.", subscription.id)

    if removed:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    return sent
