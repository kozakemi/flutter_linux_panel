#!/usr/bin/env python3
"""Desktop agent for the Flutter Linux Panel remote Launchpad."""

import argparse
import asyncio
import base64
import json
import os
import pathlib
import signal
import sys
from typing import Any

import websockets


def load_config(path: pathlib.Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        config = json.load(stream)
    if not isinstance(config.get("actions"), list):
        raise ValueError("config must contain an actions array")
    return config


def registration(config: dict[str, Any], base_dir: pathlib.Path) -> dict[str, Any]:
    actions = []
    for action in config["actions"]:
        item = {"id": action["id"], "name": action["name"]}
        icon = action.get("icon")
        if icon:
            icon_path = pathlib.Path(icon)
            if not icon_path.is_absolute():
                icon_path = base_dir / icon_path
            data = icon_path.read_bytes()
            if len(data) > 512 * 1024:
                raise ValueError(f"icon is larger than 512 KB: {icon_path}")
            item["iconBase64"] = base64.b64encode(data).decode("ascii")
            item["iconFormat"] = icon_path.suffix.lower().lstrip(".")
        actions.append(item)
    return {
        "type": "registerActions",
        "clientId": config["clientId"],
        "clientName": config.get("clientName", config["clientId"]),
        "actions": actions,
    }


async def execute_action(
    websocket: Any,
    send_lock: asyncio.Lock,
    action: dict[str, Any],
    request_id: str,
) -> None:
    command = action.get("command")
    if not isinstance(command, list) or not command:
        result = {"success": False, "message": "command must be an array"}
    else:
        try:
            cwd = action.get("cwd")
            process = await asyncio.create_subprocess_exec(
                *[str(part) for part in command],
                cwd=cwd,
                env=os.environ.copy(),
                start_new_session=True,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            if action.get("wait", False):
                timeout = float(action.get("timeout", 60))
                exit_code = await asyncio.wait_for(process.wait(), timeout)
                result = {
                    "success": exit_code == 0,
                    "message": f"执行完成，退出码 {exit_code}",
                }
            else:
                result = {
                    "success": True,
                    "message": f"已启动，PID {process.pid}",
                }
        except Exception as error:
            result = {"success": False, "message": str(error)}
    response = {"type": "result", "requestId": request_id, **result}
    async with send_lock:
        await websocket.send(json.dumps(response, ensure_ascii=False))


async def run_agent(uri: str, config_path: pathlib.Path) -> None:
    while True:
        try:
            config = load_config(config_path)
            payload = registration(config, config_path.parent)
            actions = {item["id"]: item for item in config["actions"]}
            print(f"正在连接 {uri}")
            async with websockets.connect(
                uri,
                ping_interval=20,
                ping_timeout=20,
                max_size=2 * 1024 * 1024,
            ) as websocket:
                await websocket.send(json.dumps(payload, ensure_ascii=False))
                print(f"已连接并注册 {len(actions)} 个按钮")
                send_lock = asyncio.Lock()
                async for raw_message in websocket:
                    message = json.loads(raw_message)
                    if message.get("type") != "invoke":
                        print(message)
                        continue
                    action_id = message.get("actionId")
                    request_id = str(message.get("requestId", ""))
                    action = actions.get(action_id)
                    if action is None:
                        async with send_lock:
                            await websocket.send(
                                json.dumps(
                                    {
                                        "type": "result",
                                        "requestId": request_id,
                                        "success": False,
                                        "message": f"未知操作：{action_id}",
                                    },
                                    ensure_ascii=False,
                                )
                            )
                        continue
                    print(f"执行：{action.get('name', action_id)}")
                    asyncio.create_task(
                        execute_action(websocket, send_lock, action, request_id)
                    )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            print(f"连接中断：{error}；3 秒后重连", file=sys.stderr)
            await asyncio.sleep(3)


def main() -> None:
    parser = argparse.ArgumentParser(description="Remote Launchpad desktop agent")
    parser.add_argument("--host", required=True, help="开发板 IP 地址")
    parser.add_argument("--token", required=True, help="开发板远程 Web 的 4 字符令牌")
    parser.add_argument(
        "--config",
        type=pathlib.Path,
        default=pathlib.Path(__file__).with_name("config.example.json"),
    )
    arguments = parser.parse_args()
    uri = (
        f"ws://{arguments.host}:19080/ws/launchpad"
        f"?token={arguments.token.upper()}"
    )
    try:
        asyncio.run(run_agent(uri, arguments.config.resolve()))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    main()
