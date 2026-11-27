"""테스트용 가짜 JPEG bytes. 디코드는 안 되고 SOF 마커만 맞다. pytest와 mp_check가 함께 쓴다."""


def make_jpeg(w=300, h=300, marker=0xC0, size=0):
    app0 = bytes([0xFF, 0xE0, 0x00, 0x10]) + b"JFIF\x00" + bytes(9)
    sof = bytes([0xFF, marker, 0x00, 0x11, 0x08, h >> 8, h & 0xFF, w >> 8, w & 0xFF, 0x03]) + bytes(9)
    body = bytes([0xFF, 0xD8]) + app0 + sof + bytes([0xFF, 0xDA, 0x00, 0x02])
    pad = max(0, size - len(body) - 2)
    return body + bytes(pad) + bytes([0xFF, 0xD9])
