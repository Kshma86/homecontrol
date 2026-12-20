"""One paired TS0041 remote, live non-retained events, existing Play ownership."""
import json
import time
from mqtt_monitor_service import TopicMonitorState

BUTTON_ADDRESS = '0xa4c13880389669f1'
BUTTON_TOPIC = 'zigbee/' + BUTTON_ADDRESS

class LightButtonMonitor(TopicMonitorState):
    def __init__(self, host, port, handler, *, monotonic=time.monotonic):
        super().__init__(host, port, client_id='hc-play-light-button',
            thread_name='light-button-mqtt-monitor', subscriptions=lambda: [BUTTON_TOPIC],
            max_raw_messages=0)
        self.handler = handler
        self.clock = monotonic
        self._previous = None
        self.last_action = None
        self.last_action_at = None
        self.last_result = None

    def _on_message(self, client, userdata, msg):
        # Do not subscribe to /action as well: that would execute a click twice.
        if msg.topic != BUTTON_TOPIC or msg.retain or len(msg.payload) > 4096:
            return
        try:
            payload = json.loads(msg.payload)
        except (ValueError, UnicodeError):
            return
        action = payload.get('action') if isinstance(payload, dict) else None
        if action not in ('single', 'double', 'hold'):
            return
        now = self.clock()
        with self.lock:
            if self._stop.is_set():
                return
            if self._previous and self._previous[0] == action and now - self._previous[1] < .8:
                return
            self._previous = (action, now)
            self.last_action, self.last_action_at = action, time.time()
        try:
            result = self.handler(action)
        except Exception as exc:
            with self.lock:
                self.last_result = {'ok': False, 'error': 'A gombnyomás feldolgozása sikertelen.'}
        else:
            with self.lock:
                self.last_result = result

    def worker_status(self):
        result = super().worker_status()
        with self.lock:
            result.update(button_address=BUTTON_ADDRESS, last_button_action=self.last_action,
                          last_button_action_at=self.last_action_at, last_button_result=self.last_result)
        return result
