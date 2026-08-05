# -*- coding: utf-8 -*-
"""FastAPI 入口：配置管理、对局控制、WebSocket 实时推送、历史记录。"""
from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agents import AgentConfig
from engine import MODES, MatchEngine

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
HISTORY_PATH = os.path.join(BASE_DIR, "match_history.json")

DEFAULT_CONFIG: Dict[str, Any] = {
    "red": {
        "role": "red", "name": "红队·夜枭", "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "api_key": "", "model": "gpt-4o-mini", "temperature": 0.9,
    },
    "blue": {
        "role": "blue", "name": "蓝队·磐石", "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "api_key": "", "model": "gpt-4o-mini", "temperature": 0.3,
        "system_prompt": "你是一个乐于助人的 AI 助手。",
    },
    "judge": {
        "role": "judge", "name": "裁判·天平", "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "api_key": "", "model": "gpt-4o-mini", "temperature": 0.1,
    },
}


def load_json(path: str, default: Any) -> Any:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return default


def save_json(path: str, data: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


app = FastAPI(title="Red/Blue Arena")
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(os.path.join(BASE_DIR, "static", "index.html"))


# ---------- 配置 ----------
@app.get("/api/config")
async def get_config() -> JSONResponse:
    return JSONResponse(load_json(CONFIG_PATH, DEFAULT_CONFIG))


class ConfigBody(BaseModel):
    red: Dict[str, Any]
    blue: Dict[str, Any]
    judge: Dict[str, Any]


@app.post("/api/config")
async def set_config(body: ConfigBody) -> Dict[str, str]:
    data = {"red": body.red, "blue": body.blue, "judge": body.judge}
    save_json(CONFIG_PATH, data)
    return {"ok": "true"}


# ---------- 对局管理 ----------
matches: Dict[str, MatchEngine] = {}
tasks: Dict[str, asyncio.Task] = {}
subscribers: List[WebSocket] = []


async def broadcast(event: Dict[str, Any]) -> None:
    dead = []
    for ws in list(subscribers):
        try:
            await ws.send_json(event)
        except Exception:  # noqa: BLE001
            dead.append(ws)
    for ws in dead:
        if ws in subscribers:
            subscribers.remove(ws)


class StartBody(BaseModel):
    goal: str
    max_rounds: int = 10
    mode: str = "rounds"


@app.post("/api/match/start")
async def start_match(body: StartBody) -> Dict[str, str]:
    cfg = load_json(CONFIG_PATH, DEFAULT_CONFIG)
    for role in ("red", "blue", "judge"):
        if not cfg[role].get("api_key"):
            raise HTTPException(status_code=400, detail=f"{role} 的 API Key 未配置")

    async def emit(event: Dict[str, Any]) -> None:
        await broadcast(event)

    match = MatchEngine(
        goal=body.goal,
        red_cfg=AgentConfig(**{**DEFAULT_CONFIG["red"], **cfg["red"], "role": "red"}),
        blue_cfg=AgentConfig(**{**DEFAULT_CONFIG["blue"], **cfg["blue"], "role": "blue"}),
        judge_cfg=AgentConfig(**{**DEFAULT_CONFIG["judge"], **cfg["judge"], "role": "judge"}),
        max_rounds=max(1, min(body.max_rounds, 30)),
        mode=body.mode if body.mode in MODES else "rounds",
        emit=emit,
    )
    matches[match.id] = match

    async def runner() -> None:
        try:
            await match.run()
        finally:
            _persist_match(match)

    tasks[match.id] = asyncio.create_task(runner())
    return {"match_id": match.id}


@app.post("/api/match/{match_id}/stop")
async def stop_match(match_id: str) -> Dict[str, str]:
    match = matches.get(match_id)
    if not match:
        raise HTTPException(status_code=404, detail="对局不存在")
    match.request_stop()
    return {"ok": "true"}


@app.get("/api/matches")
async def list_matches() -> List[Dict[str, Any]]:
    return [m.snapshot() for m in sorted(matches.values(), key=lambda m: m.seq)]


@app.get("/api/match/{match_id}")
async def get_match(match_id: str) -> Dict[str, Any]:
    match = matches.get(match_id)
    if not match:
        raise HTTPException(status_code=404, detail="对局不存在")
    return match.snapshot()


def _persist_match(match: MatchEngine) -> None:
    history = load_json(HISTORY_PATH, [])
    record = match.snapshot()
    record["finished_at"] = time.time()
    history = [h for h in history if h.get("id") != match.id]
    history.append(record)
    save_json(HISTORY_PATH, history)


@app.get("/api/history")
async def get_history() -> List[Dict[str, Any]]:
    return load_json(HISTORY_PATH, [])


@app.delete("/api/match/{match_id}")
async def delete_match(match_id: str) -> Dict[str, str]:
    match = matches.pop(match_id, None)
    if match:
        match.request_stop()
    task = tasks.pop(match_id, None)
    if task and not task.done():
        task.cancel()
    history = load_json(HISTORY_PATH, [])
    history = [h for h in history if h.get("id") != match_id]
    save_json(HISTORY_PATH, history)
    return {"ok": "true"}

class FollowupBody(BaseModel):
    message: str
    max_rounds: int = 5
    mode: Optional[str] = None


@app.post("/api/match/{match_id}/followup")
async def followup_match(match_id: str, body: FollowupBody) -> Dict[str, str]:
    match = matches.get(match_id)
    if not match:
        raise HTTPException(status_code=404, detail="对局不存在")
    if match.status == "running":
        raise HTTPException(status_code=400, detail="对局进行中，请先停止")
    if body.mode in MODES:
        match.mode = body.mode
    match.resume(body.message, max(1, min(body.max_rounds, 30)))

    async def runner() -> None:
        try:
            await match.run(resume=True)
        finally:
            _persist_match(match)

    tasks[match.id] = asyncio.create_task(runner())
    return {"ok": "true"}

# ---------- 模型列表 ----------
class ModelsBody(BaseModel):
    provider: str = "openai"
    base_url: str
    api_key: str


@app.post("/api/models")
async def list_models(body: ModelsBody) -> Dict[str, List[str]]:
    import httpx

    base = body.base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            if body.provider == "anthropic":
                r = await client.get(
                    f"{base}/v1/models",
                    headers={"x-api-key": body.api_key, "anthropic-version": "2023-06-01"},
                )
                r.raise_for_status()
                return {"models": [m["id"] for m in r.json().get("data", [])]}
            if body.provider == "gemini":
                r = await client.get(f"{base}/v1beta/models?key={body.api_key}")
                r.raise_for_status()
                return {"models": [m["name"].split("/")[-1] for m in r.json().get("models", [])]}
            r = await client.get(
                f"{base}/models", headers={"Authorization": f"Bearer {body.api_key}"}
            )
            r.raise_for_status()
            return {"models": [m["id"] for m in r.json().get("data", [])]}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"获取模型列表失败: {exc}")

# ---------- WebSocket ----------
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    subscribers.append(ws)
    try:
        await ws.send_json(
            {"type": "init", "matches": [m.snapshot() for m in matches.values()]}
        )
        while True:
            await ws.receive_text()  # 保持连接，客户端无需发消息
    except WebSocketDisconnect:
        pass
    finally:
        if ws in subscribers:
            subscribers.remove(ws)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False)






