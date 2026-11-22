"""Consumable reads and explicit maintenance acknowledgements through MIIO."""
import ast
from collections import OrderedDict
import copy
import json
import re
import threading
import time


PROPERTIES = {
    "main_brush": {"hours": (9, 1), "percent": (9, 2)},
    "side_brush": {"hours": (10, 1), "percent": (10, 2)},
    "filter": {"percent": (11, 1), "hours": (11, 2)},
    "sensors": {"percent": (16, 1), "hours": (16, 2)},
}
RESET_ACTIONS = {"main_brush": 9, "side_brush": 10, "filter": 11, "sensors": 16}


def validate_reset_request(payload):
    if (not isinstance(payload, dict) or set(payload) != {"consumable", "request_id"}
            or not isinstance(payload.get("consumable"), str)
            or payload["consumable"] not in RESET_ACTIONS
            or not isinstance(payload.get("request_id"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", payload["request_id"])):
        raise ValueError("Invalid consumable acknowledgement request")
    return payload["consumable"], payload["request_id"]


def action_accepted(output, siid):
    for line in reversed(output.splitlines()):
        try:
            reply = ast.literal_eval(line.strip())
        except (SyntaxError, ValueError):
            continue
        if isinstance(reply, list) and len(reply) == 1:
            reply = reply[0]
        if isinstance(reply, dict) and type(reply.get("code")) is int:
            if reply.get("siid", siid) != siid or reply.get("aiid", 1) != 1:
                return None
            return reply["code"] == 0
    return None


def decode_consumables(output):
    rows = None
    for line in reversed(output.splitlines()):
        try:
            candidate = ast.literal_eval(line.strip())
        except (SyntaxError, ValueError):
            continue
        if isinstance(candidate, list) and candidate:
            rows = candidate
            break
    if rows is None:
        raise ValueError("Missing consumable property response")
    values = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("code") != 0:
            continue
        value = row.get("value")
        if type(value) is not int or value < 0:
            continue
        values[(row.get("siid"), row.get("piid"))] = value
    items = {}
    for name, fields in PROPERTIES.items():
        item = {}
        for field, key in fields.items():
            value = values.get(key)
            maximum = 100 if field == "percent" else 65535
            item[field] = value if value is not None and value <= maximum else None
        items[name] = item
    if not any(value is not None for item in items.values() for value in item.values()):
        raise ValueError("No valid consumable counters")
    return items


class ConsumablesReader:
    def __init__(self, transport, *, interval=900, retry=60,
                 clock=time.monotonic, timestamp=time.time, sleep=time.sleep):
        self.transport = transport
        self.interval, self.retry = interval, retry
        self.clock, self.timestamp = clock, timestamp
        self.next_poll = 0
        self.latest = None
        self.lock = threading.RLock()
        self.sleep = sleep
        self.reset_results = OrderedDict()

    def poll(self, force=False):
        with self.lock:
            return self._poll(force)

    def _poll(self, force):
        now = self.clock()
        if not force and now < self.next_poll:
            return None
        attempted_at = int(self.timestamp())
        query = [{"did": f"{siid}-{piid}", "siid": siid, "piid": piid}
                 for fields in PROPERTIES.values() for siid, piid in fields.values()]
        try:
            output = self.transport(["raw_command", "get_properties", json.dumps(query)])
            items = decode_consumables(output)
            complete = all(value is not None for item in items.values() for value in item.values())
            self.latest = {
                "items": items,
                "sampled_at": attempted_at,
                "last_attempt_at": attempted_at,
                "error": None if complete else "partial_response",
            }
            self.next_poll = self.clock() + (self.interval if complete else self.retry)
        except (RuntimeError, ValueError):
            self.next_poll = self.clock() + self.retry
            failed = copy.deepcopy(self.latest) if self.latest else {"items": {}, "sampled_at": None}
            failed.update({"last_attempt_at": attempted_at, "error": "read_failed"})
            return failed
        return copy.deepcopy(self.latest)

    def results(self):
        with self.lock:
            return copy.deepcopy(dict(self.reset_results))

    def _remember(self, consumable, request_id, status, message):
        result = {"consumable": consumable, "request_id": request_id, "status": status,
                  "message": message, "ts": int(self.timestamp())}
        self.reset_results[request_id] = result
        while len(self.reset_results) > 32:
            self.reset_results.popitem(last=False)
        return copy.deepcopy(result)

    def reject(self, payload, message):
        consumable, request_id = validate_reset_request(payload)
        with self.lock:
            if request_id in self.reset_results:
                return copy.deepcopy(self.reset_results[request_id])
            return self._remember(consumable, request_id, "rejected", message)

    def reset(self, payload):
        consumable, request_id = validate_reset_request(payload)
        with self.lock:
            previous = self.reset_results.get(request_id)
            if previous:
                if previous["consumable"] != consumable:
                    raise ValueError("Acknowledgement request ID already used for another consumable")
                return copy.deepcopy(previous), None
            siid = RESET_ACTIONS[consumable]
            # Remember before I/O too: an ambiguous/cancelled action must never
            # be replayed automatically, even when its readback fails.
            self._remember(consumable, request_id, "unconfirmed",
                           "A nyugtázás nem igazolt. Ellenőrizd az appban az aktuális értéket.")
            self.next_poll = 0
            try:
                accepted = action_accepted(self.transport(["call_action_by", str(siid), "1"]), siid)
            except RuntimeError:
                accepted = None
            if accepted is False:
                return self._remember(consumable, request_id, "rejected",
                                      "A robot elutasította a nyugtázást."), None
            sample = None
            for attempt in range(3 if accepted else 1):
                sample = self.poll(force=True)
                item = sample.get("items", {}).get(consumable, {})
                if (accepted is True and sample.get("error") != "read_failed"
                        and item.get("percent") == 100 and (item.get("hours") or 0) > 0):
                    return self._remember(consumable, request_id, "verified",
                                          "Nyugtázva: a robot számlálója 100%-ra visszaállt."), sample
                if sample.get("error") == "read_failed":
                    break
                if accepted and attempt < 2:
                    self.sleep(0.5)
            self.next_poll = min(self.next_poll, self.clock() + self.retry)
            return copy.deepcopy(self.reset_results[request_id]), sample
