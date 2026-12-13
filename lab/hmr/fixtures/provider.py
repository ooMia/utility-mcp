"""Trusted fixture loaded in a fresh namespace for each generation."""

from utility_mcp.tools.calendar.nth_weekday_of_month import nth_weekday_of_month


class Provider:
    def __init__(self, token):
        self.token = token
        self.closed = False

    def close(self):
        self.closed = True

    def stable(self):
        if self.closed:
            raise RuntimeError("provider closed")
        return {"ok": True}

    def echo(self, text):
        self.stable()
        if text == "monday":
            return {
                "token": self.token,
                **nth_weekday_of_month(2026, 1, self.ordinal, text),
            }
        return {"token": self.token, "echo": text}

    def edited(self, value):
        return self.echo(value)
