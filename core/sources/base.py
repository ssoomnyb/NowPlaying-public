class Source:
    id = ""
    auth_kind = "none"  # "none" | "oauth"

    def is_ready(self):
        raise Exception("not implemented")

    def fetch(self, now):
        raise Exception("not implemented")

    def refresh_auth(self):
        pass
