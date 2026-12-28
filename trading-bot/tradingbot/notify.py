"""Phone alerts through ntfy and/or Discord. Sent in the background so a slow alert never delays a stop."""
import logging
import os
import queue
import threading

from .net import NetError, request

log = logging.getLogger("bot.notify")
TITLES = {"opportunity": "Opportunity", "opened": "Trade opened", "closed": "Trade closed", "stop": "Stop-loss hit",
          "target": "Take-profit hit", "error": "Bot error", "risk": "Risk limit"}


class Notifier:
    def __init__(self):
        self.topic, self.discord = os.environ.get("NTFY_TOPIC", ""), os.environ.get("DISCORD_WEBHOOK_URL", "")
        self.ntfy_url = os.environ.get("NTFY_URL", "https://ntfy.sh")
        self.queue = queue.Queue(maxsize=200)
        if self.enabled:
            threading.Thread(target=self._work, daemon=True).start()

    @property
    def enabled(self):
        return bool(self.topic or self.discord)

    def send(self, kind, message):
        if self.enabled and kind in TITLES:
            try:
                self.queue.put_nowait((kind, message))
            except queue.Full:
                log.warning("Alert queue is full; dropped: %s", message)

    def _work(self):
        while True:
            self.deliver(*self.queue.get())
            self.queue.task_done()

    def deliver(self, kind, message):
        title = TITLES[kind]
        jobs = []
        if self.topic:
            jobs.append((self.ntfy_url, dict(topic=self.topic, title=title, message=message, priority=5 if kind in ("error", "risk") else 3)))
        if self.discord:
            jobs.append((self.discord, dict(content=f"**{title}**\n{message}"[:1900], allowed_mentions={"parse": []})))
        for url, body in jobs:
            try:
                request("POST", url, body=body)
            except NetError as e:
                log.warning("Alert not delivered: %s", e)
