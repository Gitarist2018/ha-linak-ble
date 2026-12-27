"""Conservative full-travel recognition; never controls the motor."""

EVENT_TRAVEL = "linak_ble_remote_full_travel"
TRAVEL_TYPES = {"open": "full_open_completed", "closed": "full_close_completed"}


class FullTravel:
    """Track one commanded, observed end-to-end movement."""

    def __init__(self, value, speed, target, options, classify):
        self.target = target
        self.options = options
        self.classify = classify
        self.last = value
        self.moving = False
        self.end_samples = 0
        self.start_samples = 0
        self.complete = False
        self.valid = False
        self.sign = 1 if options.get("opened", 40) > options.get("closed", 2670) else -1
        if target == "closed":
            self.sign = -self.sign
        try:
            self.valid = speed == 0 and classify(value, options) == (
                "closed" if target == "open" else "open")
        except Exception:
            pass

    def observe(self, value, speed):
        """Return True once on two stationary end samples after observed motion."""
        if not self.valid or self.complete:
            return False
        try:
            limit = self.classify(value, self.options)
        except Exception:
            self.valid = False
            return False

        delta = (value - self.last) * self.sign
        self.last = value
        if delta < 0:
            self.valid = False
        elif speed:
            if speed * self.sign <= 0 or self.end_samples:
                self.valid = False
            elif delta > 0:
                self.moving = True
        elif limit == self.target and self.moving:
            self.end_samples += 1
            if self.end_samples >= 2:
                self.complete = True
                return True
        elif self.moving or limit == "between" or delta:
            # An intermediate stationary sample, or movement never witnessed,
            # cannot establish one uninterrupted trip.
            self.valid = False
        else:
            self.start_samples += 1
            if self.start_samples >= 2:
                self.valid = False
        return False
