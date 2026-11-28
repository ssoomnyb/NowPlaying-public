class Source:
    id = ""
    auth_kind = "none"  # "none" | "oauth"
    needs_network = True  # False면 Tab5가 Wi-Fi 연결을 건너뛴다

    def is_ready(self):
        raise Exception("not implemented")

    def fetch(self, now):
        raise Exception("not implemented")

    def refresh_auth(self):
        pass
