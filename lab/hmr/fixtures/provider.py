"""Trusted fixture loaded in a fresh namespace for each generation."""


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
        return {"token": self.token, "echo": text}

    def edited(self, value):
        return self.echo(value)
