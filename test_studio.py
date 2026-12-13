"""Run: python test_studio.py - checks camera addresses built by the app (no camera needed)."""
from motion_studio import camera_url, describe, hide_password, is_live

assert camera_url("phone", " 192.168.1.23 ") == "http://192.168.1.23:8080/video"
assert camera_url("phone", "10.0.0.5", "4747") == "http://10.0.0.5:4747/video"
assert camera_url("cctv", "192.168.1.64", "", "admin", "p@ss:word/1", "/Streaming/Channels/101") == \
    "rtsp://admin:p%40ss%3Aword%2F1@192.168.1.64:554/Streaming/Channels/101", "special characters escaped"
assert camera_url("cctv", "192.168.1.64", "8554", "", "", "stream1") == "rtsp://192.168.1.64:8554/stream1"
assert camera_url("link", " rtsp://x/y ") == "rtsp://x/y"

assert hide_password("rtsp://admin:secret@1.2.3.4:554/a") == "rtsp://admin:•••@1.2.3.4:554/a"
assert hide_password("http://1.2.3.4:8080/video") == "http://1.2.3.4:8080/video"

cams = [{"name": "Front door", "url": "rtsp://a:b@1.2.3.4/s"}]
assert describe(0) == "webcam 1"
assert describe("rtsp://a:b@1.2.3.4/s", cams) == "Front door"
assert describe("rtsp://a:b@9.9.9.9/s", cams) == "rtsp://a:•••@9.9.9.9/s", "never show a password"
assert describe(r"C:\clips\walk.mp4") == "walk.mp4"
assert is_live(1) and is_live("http://x:8080/video") and not is_live("clip.mp4")
print("ok")
