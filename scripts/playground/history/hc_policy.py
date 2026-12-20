"""Exact power hysteresis from the selected, already local HC backend image."""
def _update_fan(self, power, config, now):
    desired = self.fan_active
    if power is not None:
        if self.fan_active and power <= float(config['fan_off_w']):
            desired = False
        elif not self.fan_active and power >= float(config['fan_on_w']):
            desired = True
        else:
            self.fan_candidate_since = None
            return
    if desired == self.fan_active:
        self.fan_candidate_since = None
        return
    if self.fan_candidate_since is None:
        self.fan_candidate_since = now
        return
    delay = int(config['fan_on_seconds'] if desired else config['fan_off_seconds'])
    if now - self.fan_candidate_since >= delay:
        self.fan_active = desired
        self.fan_candidate_since = None
