import hashlib
import logging
import math
import os
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Query
from fastapi.staticfiles import StaticFiles

# Prevent httpx/httpcore from ever logging full request URLs containing API keys
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
ENV_PATH = BASE_DIR / ".env"

TENCENT_SEARCH_URL = "https://apis.map.qq.com/ws/place/v1/search"
TENCENT_TIMEOUT_SEC = 8.0
CACHE_TTL_SEC = 86400  # 24h per ~100m grid cell (lat/lng rounded to 3 decimals + radius)
CACHE_MAX = 2000
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _cache_put(key: str, payload: dict[str, Any]) -> None:
    now = time.time()
    for k in [k for k, v in _CACHE.items() if now - v[0] >= CACHE_TTL_SEC]:
        del _CACHE[k]
    while len(_CACHE) >= CACHE_MAX:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = (now, payload)


CATEGORY_IMAGES: dict[str, list[str]] = {
    "hotpot": [
        "https://images.unsplash.com/photo-1569718212165-3a8278d5f624?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1555126634-323283e090fa?auto=format&fit=crop&w=480&q=80",
    ],
    "spicy": [
        "https://images.unsplash.com/photo-1555126634-323283e090fa?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1541696432-82c6da8ce7bf?auto=format&fit=crop&w=480&q=80",
    ],
    "bbq": [
        "https://images.unsplash.com/photo-1544025162-d76694265947?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1529193591184-b1d58069ecdd?auto=format&fit=crop&w=480&q=80",
    ],
    "cantonese": [
        "https://images.unsplash.com/photo-1563245372-f21724e3856d?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1496116218417-1a781b1c416c?auto=format&fit=crop&w=480&q=80",
    ],
    "noodle": [
        "https://images.unsplash.com/photo-1585032226651-759b368d7246?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1552611052-33e04de081de?auto=format&fit=crop&w=480&q=80",
    ],
    "dumpling": [
        "https://images.unsplash.com/photo-1496116218417-1a781b1c416c?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1534422298391-e4f8c172dddb?auto=format&fit=crop&w=480&q=80",
    ],
    "burger": [
        "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1550547660-d9450f859349?auto=format&fit=crop&w=480&q=80",
    ],
    "japanese": [
        "https://images.unsplash.com/photo-1579871494447-9811cf80d66c?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1553621042-f6e147245754?auto=format&fit=crop&w=480&q=80",
    ],
    "western": [
        "https://images.unsplash.com/photo-1563379926898-05f4575a45d8?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1513104890138-7c749659a591?auto=format&fit=crop&w=480&q=80",
    ],
    "light": [
        "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=480&q=80",
    ],
    "dessert": [
        "https://images.unsplash.com/photo-1509042239860-f550ce710b93?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1551024601-bec78aea704b?auto=format&fit=crop&w=480&q=80",
    ],
    "chinese_fast": [
        "https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=480&q=80",
        "https://images.unsplash.com/photo-1512058564366-18510be2db19?auto=format&fit=crop&w=480&q=80",
    ],
}

IMAGE_MATCH_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("hotpot", ("火锅", "串串", "麻辣烫", "冒菜", "寿喜烧", "涮")),
    ("bbq", ("烧烤", "烤肉", "烤串", "炙", "炭火")),
    ("japanese", ("日本", "日料", "寿司", "刺身", "居酒屋", "拉面", "豚骨", "天妇罗")),
    ("burger", ("麦当劳", "肯德基", "汉堡", "炸鸡", "kfc", "mcdonald", "华莱士", "塔斯汀", "西式快餐")),
    ("western", ("西餐", "披萨", "必胜客", "牛排", "意面", "萨莉亚", "法国", "意大利", "东南亚", "泰国", "咖喱", "韩国", "韩式", "拌饭")),
    ("light", ("轻食", "沙拉", "素食", "赛百味", "subway", "wagas", "三明治", "果蔬", "健康")),
    ("noodle", ("面", "粉", "米线", "螺蛳", "抄手", "云吞", "馄饨")),
    ("dumpling", ("生煎", "饺", "包", "点心", "早茶", "饼", "馍")),
    ("spicy", ("川", "湘", "辣", "酸菜鱼", "烤鱼", "水煮", "重庆", "成都", "湖南", "江西", "牛蛙", "干锅", "小龙虾")),
    ("cantonese", ("粤", "茶餐厅", "酒楼", "潮汕", "顺德", "烧腊", "煲仔", "椰子鸡", "汤", "海鲜", "江浙", "本帮", "徽", "鲁")),
    ("dessert", ("咖啡", "茶饮", "奶茶", "甜品", "蛋糕", "烘焙", "面包", "冰")),
]

CUISINE_BUCKET_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("轻食健康", ("轻食", "沙拉", "健康", "素食", "果蔬", "赛百味", "subway", "wagas", "三明治", "粥")),
    ("川湘重口", ("川", "湘", "麻辣", "火锅", "串串", "冒菜", "酸菜鱼", "烤鱼", "水煮", "牛蛙", "烧烤", "烤肉", "重庆", "湖南", "江西", "小龙虾", "辣椒", "干锅")),
    ("面食粉类", ("面", "粉", "米线", "螺蛳", "饺", "馄饨", "抄手", "云吞", "包", "生煎", "馍", "饼")),
    ("日韩西餐", ("日本", "日料", "寿司", "刺身", "居酒屋", "韩", "拌饭", "炸鸡", "披萨", "必胜客", "意面", "萨莉亚", "牛排", "西餐", "泰", "越", "咖喱", "东南亚")),
]

SPICY_KW = ("川", "湘", "辣", "麻", "火锅", "串串", "冒菜", "螺蛳", "酸菜鱼", "烤鱼", "烧烤", "重庆", "湖南", "江西", "牛蛙", "干锅")
LIGHT_KW = ("轻食", "沙拉", "粥", "粤", "潮汕", "汤", "素", "蒸", "养生", "肠粉", "椰子鸡", "白切", "赛百味", "subway", "三明治", "清真", "茶餐厅", "海鲜")

app = FastAPI(title="今天吃什么", version="2.0.0")


def load_tencent_map_key() -> str:
    key = os.getenv("TENCENT_MAP_KEY")
    if key is not None:
        return key.strip()

    if ENV_PATH.is_file():
        for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "TENCENT_MAP_KEY":
                val = v.strip().strip("'\"")
                if val:
                    return val
    return ""


def _stable_hash(text: str) -> int:
    return int(hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16)


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return max(1, int(round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)))))


def format_category(raw_category: str) -> str:
    parts = [p.strip() for p in (raw_category or "").split(":") if p.strip() and p.strip() != "美食"]
    if not parts:
        return "餐饮美食"
    return parts[-1]


def enrich_poi(title: str, raw_category: str) -> tuple[str, str, str]:
    combined = f"{title} {raw_category}".lower()
    h = _stable_hash(f"{title}:{raw_category}")

    cuisine = "快餐简餐"
    for label, kws in CUISINE_BUCKET_RULES:
        if any(k in combined for k in kws):
            cuisine = label
            break

    if any(k in combined for k in SPICY_KW):
        flavor = "香辣"
    elif any(k in combined for k in LIGHT_KW) or cuisine == "轻食健康":
        flavor = "清淡"
    else:
        flavor = "咸鲜"

    img_group = "chinese_fast"
    for group, kws in IMAGE_MATCH_RULES:
        if any(k in combined for k in kws):
            img_group = group
            break
    pool = CATEGORY_IMAGES[img_group]
    image = pool[h % len(pool)]
    return cuisine, flavor, image


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "what-to-eat",
        "provider": "tencent_lbs",
        "key_configured": bool(load_tencent_map_key()),
        "port": 8105,
    }


@app.get("/api/nearby-food")
async def nearby_food(
    lat: float = Query(22.5431, ge=-90.0, le=90.0),
    lng: float = Query(114.0579, ge=-180.0, le=180.0),
    radius: int = Query(1000, ge=100, le=5000),
) -> dict[str, Any]:
    api_key = load_tencent_map_key()
    if not api_key:
        return {
            "ok": False,
            "status": "config_error",
            "source": "tencent_lbs",
            "message": "服务端未配置腾讯位置服务密钥，请联系管理员检查 .env",
            "radius": radius,
            "total": 0,
            "items": [],
        }

    clean_radius = max(100, min(int(radius), 5000))
    g_lat, g_lng = round(lat, 3), round(lng, 3)
    cache_key = f"{g_lat:.3f},{g_lng:.3f},{clean_radius}"
    cached = _CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < CACHE_TTL_SEC:
        return {**cached[1], "cache": "hit"}

    params = {
        "boundary": f"nearby({g_lat:.3f},{g_lng:.3f},{clean_radius})",
        "keyword": "美食",
        "filter": "category=美食",
        "page_size": "20",
        "orderby": "_distance",
        "key": api_key,
    }

    timeout = httpx.Timeout(TENCENT_TIMEOUT_SEC, connect=4.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(TENCENT_SEARCH_URL, params=params)
        if resp.status_code != 200:
            return {
                "ok": False,
                "status": "http_error",
                "source": "tencent_lbs",
                "message": f"腾讯位置服务响应异常（HTTP {resp.status_code}），请稍后重试",
                "radius": clean_radius,
                "total": 0,
                "items": [],
            }
        body = resp.json()
    except httpx.TimeoutException:
        return {
            "ok": False,
            "status": "timeout",
            "source": "tencent_lbs",
            "message": "周边餐饮检索超时，请检查网络后重试",
            "radius": clean_radius,
            "total": 0,
            "items": [],
        }
    except Exception:
        return {
            "ok": False,
            "status": "network_error",
            "source": "tencent_lbs",
            "message": "连接腾讯位置服务异常，请稍后重试",
            "radius": clean_radius,
            "total": 0,
            "items": [],
        }

    api_status = body.get("status")
    if api_status != 0:
        raw_msg = str(body.get("message") or "未知错误").replace(api_key, "***")
        if api_status == 121:
            friendly_msg = "腾讯位置服务 Key 今日调用额度已满（121：新 Key 默认仅 1 次/日，需在 lbs.qq.com 配额管理分配免费额度）"
        elif api_status == 120:
            friendly_msg = "周边检索并发达到上限（120），请稍候 1 秒再试"
        else:
            friendly_msg = f"腾讯位置服务接口异常（代码 {api_status}：{raw_msg}）"
        return {
            "ok": False,
            "status": "lbs_error",
            "code": api_status,
            "source": "tencent_lbs",
            "message": friendly_msg,
            "radius": clean_radius,
            "total": 0,
            "items": [],
        }

    raw_pois = body.get("data")
    if not isinstance(raw_pois, list):
        raw_pois = []

    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for poi in raw_pois:
        title = str(poi.get("title") or "").strip()
        loc = poi.get("location") or {}
        poi_lat = loc.get("lat")
        poi_lng = loc.get("lng")
        if not title or poi_lat is None or poi_lng is None:
            continue

        poi_id = str(poi.get("id") or _stable_hash(f"{title}:{poi_lat}:{poi_lng}"))
        if poi_id in seen_ids:
            continue
        seen_ids.add(poi_id)

        f_lat = round(float(poi_lat), 6)
        f_lng = round(float(poi_lng), 6)
        raw_dist = poi.get("_distance")
        if raw_dist is not None:
            try:
                dist_m = max(1, int(round(float(raw_dist))))
            except (TypeError, ValueError):
                dist_m = _haversine_m(g_lat, g_lng, f_lat, f_lng)
        else:
            dist_m = _haversine_m(g_lat, g_lng, f_lat, f_lng)

        raw_cat = str(poi.get("category") or "美食").strip()
        display_cat = format_category(raw_cat)
        address = str(poi.get("address") or "周边营业门店").strip()
        ad_info = poi.get("ad_info") or {}
        city = str(ad_info.get("city") or "").strip()
        price = None  # pass through per-capita price only if upstream provides it
        for pk in ("price", "avg_price", "cost", "per_capita"):
            try:
                pv = float(poi.get(pk))
            except (TypeError, ValueError):
                continue
            if pv > 0:
                price = round(pv)
                break
        cuisine, flavor, image = enrich_poi(title, raw_cat)

        items.append({
            "id": poi_id,
            "title": title,
            "name": title,
            "_distance": dist_m,
            "distance_m": dist_m,
            "category": display_cat,
            "raw_category": raw_cat,
            "cuisine": cuisine,
            "flavor": flavor,
            "address": address,
            "city": city,
            "price": price,
            "location": {"lat": f_lat, "lng": f_lng},
            "lat": f_lat,
            "lng": f_lng,
            "image": image,
            "source": "tencent_lbs",
        })

    items.sort(key=lambda x: x["distance_m"])

    if not items:
        return {
            "ok": True,
            "status": "empty",
            "source": "tencent_lbs",
            "radius": clean_radius,
            "center": {"lat": g_lat, "lng": g_lng},
            "total": 0,
            "lbs_count": 0,
            "message": f"周边 {clean_radius} 米内暂未搜到营业餐馆，建议切换 3km 扩大范围",
            "items": [],
        }

    payload = {
        "ok": True,
        "status": "ok",
        "source": "tencent_lbs",
        "radius": clean_radius,
        "center": {"lat": g_lat, "lng": g_lng},
        "total": len(items),
        "lbs_count": len(items),
        "message": f"周边找到 {len(items)} 家营业餐馆",
        "items": items,
    }

    payload["cache"] = "miss"
    _cache_put(cache_key, payload)
    return payload


STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8105, access_log=False)
