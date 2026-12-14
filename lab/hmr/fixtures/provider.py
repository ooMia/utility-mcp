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
        if text.startswith("cpu:"):
            from hashlib import sha256

            block = text.encode()
            for _ in range(10000):
                block = sha256(block).digest()
            return {"token": self.token, "echo": text, "digest": block.hex()}
        if text.startswith(("io:", "slow:")):
            from time import sleep

            sleep(0.01 if text.startswith("io:") else 0.5)
        if text == "monday":
            return {
                "token": self.token,
                **nth_weekday_of_month(2026, 1, self.ordinal, text),
            }
        return {"token": self.token, "echo": text}

    def edited(self, value):
        return self.echo(value)
