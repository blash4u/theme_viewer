# login.py — 키움 토큰 발급 (비밀값 로그 출력 없음)
# 기존 login.py는 토큰 발급 요청/응답 본문을 로그에 그대로 찍어
# 앱키·시크릿·토큰이 노출됐다. 이 버전은 성공/실패와 사유만 출력한다.
import json
import os
from datetime import datetime, timedelta

import requests

TOKEN_FILE = os.environ.get("TOKEN_FILE", "token.dat")


def _load_settings():
    try:
        from config import host_url, app_key, app_secret
    except ImportError:
        host_url = app_key = app_secret = ""
    host_url = os.environ.get("HOST_URL") or host_url or "https://api.kiwoom.com"
    app_key = os.environ.get("KIWOOM_APP_KEY") or app_key
    app_secret = os.environ.get("KIWOOM_APP_SECRET") or app_secret
    return host_url, app_key, app_secret


def main():
    host_url, app_key, app_secret = _load_settings()
    if not app_key or not app_secret:
        print("[login] 앱키/시크릿이 없습니다. 환경변수 또는 config.py를 확인하세요.")
        return None

    url = f"{host_url.rstrip('/')}/oauth2/token"
    body = {"grant_type": "client_credentials", "appkey": app_key, "secretkey": app_secret}
    try:
        res = requests.post(
            url,
            headers={"Content-Type": "application/json;charset=UTF-8"},
            json=body,
            timeout=10,
        )
        data = res.json()
    except Exception as e:
        # 요청 본문(비밀값 포함)은 절대 출력하지 않는다.
        print(f"[login] 토큰 발급 통신 실패: {type(e).__name__}")
        return None

    token = data.get("token") or data.get("access_token")
    if res.status_code != 200 or not token:
        # 응답 본문 전체가 아니라 사유 메시지만 출력한다.
        print(f"[login] 토큰 발급 실패 (HTTP {res.status_code}): {data.get('return_msg', '사유 없음')}")
        return None

    expires_dt = data.get("expires_dt")
    try:
        expires_at = datetime.strptime(expires_dt, "%Y%m%d%H%M%S").isoformat()
    except (TypeError, ValueError):
        expires_at = (datetime.now() + timedelta(hours=23, minutes=50)).isoformat()

    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {"access_token": token, "token_type": data.get("token_type", "bearer"),
             "expires_at": expires_at},
            f, ensure_ascii=False,
        )
    print("[login] 토큰 발급 완료 (값은 출력하지 않음).")
    return token


if __name__ == "__main__":
    main()
