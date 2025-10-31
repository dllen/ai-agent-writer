import os
import requests
from typing import Dict, List

WX_API_BASE = "https://api.weixin.qq.com"


class WeChatAPI:
    def __init__(self, appid: str, secret: str):
        self.appid = appid
        self.secret = secret
        self.access_token = ""

    def get_access_token(self) -> str:
        if not self.appid or not self.secret:
            return ""
        try:
            url = f"{WX_API_BASE}/cgi-bin/token?grant_type=client_credential&appid={self.appid}&secret={self.secret}"
            resp = requests.get(url, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            self.access_token = data.get("access_token", "")
            if not self.access_token:
                errcode = data.get("errcode")
                errmsg = data.get("errmsg")
                print(f"ERROR: 获取 access_token 失败，errcode={errcode}, errmsg={errmsg}")
            return self.access_token
        except Exception as e:
            print(f"ERROR: 获取 access_token 异常: {e}")
            return ""

    def add_material_image(self, image_path: str) -> str:
        if not self.access_token or not os.path.exists(image_path):
            return ""
        try:
            url = f"{WX_API_BASE}/cgi-bin/material/add_material?access_token={self.access_token}&type=image"
            with open(image_path, "rb") as f:
                files = {"media": f}
                resp = requests.post(url, files=files, timeout=30)
                resp.raise_for_status()
                data = resp.json()
                return data.get("media_id", "")
        except Exception as e:
            print(f"WARN: 上传永久图片素材失败: {e}")
            return ""

    def uploadimg_for_content(self, image_path: str) -> str:
        if not self.access_token or not os.path.exists(image_path):
            return ""
        try:
            url = f"{WX_API_BASE}/cgi-bin/media/uploadimg?access_token={self.access_token}"
            with open(image_path, "rb") as f:
                files = {"media": f}
                resp = requests.post(url, files=files, timeout=30)
                resp.raise_for_status()
                data = resp.json()
                return data.get("url", "")
        except Exception as e:
            print(f"WARN: 上传图文消息内图片失败: {e}")
            return ""

    def draft_add_news(self, article: Dict) -> Dict:
        if not self.access_token:
            return {"errcode": 40001, "errmsg": "invalid token"}
        try:
            url = f"{WX_API_BASE}/cgi-bin/draft/add?access_token={self.access_token}"
            payload = {"articles": [article]}
            resp = requests.post(url, json=payload, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            return {"errcode": -1, "errmsg": f"exception: {e}"}

    def draft_add_multinews(self, articles: List[Dict]) -> Dict:
        if not self.access_token:
            return {"errcode": 40001, "errmsg": "invalid token"}
        try:
            url = f"{WX_API_BASE}/cgi-bin/draft/add?access_token={self.access_token}"
            payload = {"articles": articles}
            resp = requests.post(url, json=payload, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            return {"errcode": -1, "errmsg": f"exception: {e}"}