"""Bind modern Nano physical observations to the HC command accepted by that Nano."""


def positive_uint(value):
    return type(value) is int and 0 < value <= 0xFFFFFFFF


def sample_epoch_reason(live, payload):
    """Reject a sample from an earlier gateway, Nano boot or request session."""
    if not isinstance(payload, dict):
        return "invalid_sample"
    if payload.get("state_valid") is False:
        return "invalidated_sample"
    topics = live.get("topics") or {}
    status = (topics.get("esp_nano_status") or {}).get("json") or {}
    diag = (topics.get("esp_diag") or {}).get("json") or {}
    if isinstance(diag, dict) and diag.get("boot_id") and payload.get("gateway_boot_id") != diag["boot_id"]:
        return "different_gateway_boot"
    if isinstance(status, dict) and status.get("request_protocol") == 3:
        if status.get("request_session_ready") is not True:
            return "nano_session_not_ready"
        if not positive_uint(status.get("nano_boot_id")) or not positive_uint(status.get("request_session")):
            return "invalid_nano_identity"
        if payload.get("gateway_boot_id") != status.get("gateway_boot_id") or payload.get("nano_boot_id") != status["nano_boot_id"]:
            return "different_controller_boot"
        if payload.get("sample_request_session") != status["request_session"]:
            return "different_request_session"
    return None


def request_sample_reason(live, payload, client_id, expected_argument):
    """Return None only for an accepted request and a sample at/after that request."""
    if not isinstance(payload, dict):
        return "invalid_sample"
    if payload.get("state_valid") is False:
        return "invalidated_sample"
    status = ((live.get("topics") or {}).get("esp_nano_status") or {}).get("json") or {}
    if not isinstance(status, dict):
        return "invalid_nano_status"
    if status.get("request_protocol") != 3:
        return None  # Legacy installation keeps the existing temporal checks.
    if not client_id:
        return "missing_client_request_id"
    records = [((live.get("topics") or {}).get("cmd_ack") or {})] + list(live.get("raw") or [])
    matches = []
    for record in records:
        event = record.get("json")
        if not isinstance(event, dict) or record.get("retain") is not False:
            continue
        if event.get("client_request_id") != client_id or event.get("channel") != "valve":
            continue
        if event.get("command") != "VALVE" or event.get("argument") != expected_argument:
            continue
        if event.get("stage") == "accepted" and event.get("accepted") is True and event.get("request_protocol") == 3:
            matches.append((record.get("timestamp") or 0, event))
    if not matches:
        return "nano_acceptance_not_observed"
    acknowledgement = max(matches, key=lambda entry: entry[0])[1]
    if not positive_uint(acknowledgement.get("nano_boot_id")) or not positive_uint(payload.get("nano_boot_id")):
        return "invalid_boot_identity"
    for key in ("gateway_boot_id", "nano_boot_id"):
        if not acknowledgement.get(key) or acknowledgement[key] != payload.get(key):
            return "different_controller_boot"
    session = acknowledgement.get("request_session")
    request = acknowledgement.get("request_id")
    sample_session = payload.get("sample_request_session")
    sample_request = payload.get("sample_request_id")
    if not positive_uint(session) or not positive_uint(request):
        return "invalid_request_identity"
    if not positive_uint(sample_session) or sample_session != session or not positive_uint(sample_request) or sample_request < request:
        return "sample_precedes_request"
    return None
