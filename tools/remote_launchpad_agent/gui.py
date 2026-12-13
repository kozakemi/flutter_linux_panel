#!/usr/bin/env python3
"""Tkinter graphical frontend for the Remote Launchpad agent."""

import json
import os
import pathlib
import queue
import signal
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any


APP_DIR = pathlib.Path(__file__).resolve().parent
SETTINGS_DIR = pathlib.Path.home() / ".config" / "demo1-remote-launchpad"
SETTINGS_FILE = SETTINGS_DIR / "gui.json"


class AgentWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Remote Launchpad 上位机")
        self.geometry("820x650")
        self.minsize(680, 520)

        self.process: subprocess.Popen[str] | None = None
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self.host_value = tk.StringVar()
        self.token_value = tk.StringVar()
        self.config_value = tk.StringVar(
            value=str(APP_DIR / "config.example.json")
        )
        self.status_value = tk.StringVar(value="未连接")

        self._build_ui()
        self._load_settings()
        self._load_config_preview(show_error=False)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._drain_messages)

    def _build_ui(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(3, weight=1)
        container.rowconfigure(5, weight=2)

        ttk.Label(container, text="开发板 IP").grid(
            row=0, column=0, sticky=tk.W, pady=5
        )
        ttk.Entry(container, textvariable=self.host_value).grid(
            row=0, column=1, sticky=tk.EW, padx=10, pady=5
        )
        ttk.Label(container, text="4 字符令牌").grid(
            row=0, column=2, sticky=tk.W, pady=5
        )
        token_entry = ttk.Entry(
            container, textvariable=self.token_value, width=12
        )
        token_entry.grid(row=0, column=3, sticky=tk.EW, pady=5)

        ttk.Label(container, text="配置文件").grid(
            row=1, column=0, sticky=tk.W, pady=5
        )
        ttk.Entry(container, textvariable=self.config_value).grid(
            row=1, column=1, columnspan=2, sticky=tk.EW, padx=10, pady=5
        )
        ttk.Button(container, text="选择…", command=self._choose_config).grid(
            row=1, column=3, sticky=tk.EW, pady=5
        )

        buttons = ttk.Frame(container)
        buttons.grid(row=2, column=0, columnspan=4, sticky=tk.EW, pady=(8, 10))
        self.start_button = ttk.Button(
            buttons, text="连接开发板", command=self._start
        )
        self.start_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(
            buttons, text="停止", command=self._stop, state=tk.DISABLED
        )
        self.stop_button.pack(side=tk.LEFT, padx=8)
        ttk.Button(
            buttons, text="重新读取配置", command=self._load_config_preview
        ).pack(side=tk.LEFT)
        ttk.Button(
            buttons, text="编辑配置", command=self._open_config
        ).pack(side=tk.LEFT, padx=8)
        ttk.Label(buttons, textvariable=self.status_value).pack(
            side=tk.RIGHT
        )

        action_frame = ttk.LabelFrame(container, text="将注册的按钮", padding=8)
        action_frame.grid(
            row=3, column=0, columnspan=4, sticky=tk.NSEW, pady=(0, 10)
        )
        action_frame.columnconfigure(0, weight=1)
        action_frame.rowconfigure(0, weight=1)
        self.action_tree = ttk.Treeview(
            action_frame,
            columns=("name", "command", "icon"),
            show="headings",
            height=7,
        )
        self.action_tree.heading("name", text="名称")
        self.action_tree.heading("command", text="电脑端命令")
        self.action_tree.heading("icon", text="图标")
        self.action_tree.column("name", width=130, stretch=False)
        self.action_tree.column("command", width=390)
        self.action_tree.column("icon", width=160)
        self.action_tree.grid(row=0, column=0, sticky=tk.NSEW)
        action_scroll = ttk.Scrollbar(
            action_frame, orient=tk.VERTICAL, command=self.action_tree.yview
        )
        action_scroll.grid(row=0, column=1, sticky=tk.NS)
        self.action_tree.configure(yscrollcommand=action_scroll.set)

        ttk.Label(container, text="运行日志").grid(
            row=4, column=0, columnspan=4, sticky=tk.W
        )
        log_frame = ttk.Frame(container)
        log_frame.grid(row=5, column=0, columnspan=4, sticky=tk.NSEW)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_text = tk.Text(
            log_frame,
            wrap=tk.WORD,
            state=tk.DISABLED,
            background="#111318",
            foreground="#d6e1e8",
            insertbackground="#d6e1e8",
            font=("monospace", 10),
        )
        self.log_text.grid(row=0, column=0, sticky=tk.NSEW)
        log_scroll = ttk.Scrollbar(
            log_frame, orient=tk.VERTICAL, command=self.log_text.yview
        )
        log_scroll.grid(row=0, column=1, sticky=tk.NS)
        self.log_text.configure(yscrollcommand=log_scroll.set)

    def _choose_config(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择 Launchpad 配置",
            filetypes=[("JSON 配置", "*.json"), ("所有文件", "*")],
            initialdir=str(pathlib.Path(self.config_value.get()).parent),
        )
        if selected:
            self.config_value.set(selected)
            self._load_config_preview()

    def _read_config(self) -> dict[str, Any]:
        path = pathlib.Path(self.config_value.get()).expanduser().resolve()
        with path.open("r", encoding="utf-8") as stream:
            config = json.load(stream)
        if not config.get("clientId") or not isinstance(
            config.get("actions"), list
        ):
            raise ValueError("配置必须包含 clientId 和 actions 数组")
        return config

    def _load_config_preview(self, show_error: bool = True) -> bool:
        try:
            config = self._read_config()
            self.action_tree.delete(*self.action_tree.get_children())
            for action in config["actions"]:
                command = action.get("command", [])
                self.action_tree.insert(
                    "",
                    tk.END,
                    values=(
                        action.get("name", action.get("id", "")),
                        " ".join(str(part) for part in command),
                        action.get("icon", "使用默认图标"),
                    ),
                )
            return True
        except Exception as error:
            if show_error:
                messagebox.showerror("配置读取失败", str(error))
            return False

    def _start(self) -> None:
        if self.process is not None:
            return
        host = self.host_value.get().strip()
        token = self.token_value.get().strip().upper()
        if not host:
            messagebox.showwarning("缺少地址", "请输入开发板 IP 地址")
            return
        if len(token) != 4:
            messagebox.showwarning("令牌无效", "请输入开发板显示的 4 字符令牌")
            return
        if not self._load_config_preview():
            return

        command = [
            sys.executable,
            "-u",
            str(APP_DIR / "agent.py"),
            "--host",
            host,
            "--token",
            token,
            "--config",
            str(pathlib.Path(self.config_value.get()).resolve()),
        ]
        options: dict[str, Any] = {
            "cwd": str(APP_DIR),
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options["start_new_session"] = True
        try:
            self.process = subprocess.Popen(command, **options)
        except Exception as error:
            messagebox.showerror("启动失败", str(error))
            return
        self._save_settings()
        self.status_value.set("正在连接…")
        self.start_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self._append_log("上位机已启动\n")
        threading.Thread(target=self._read_process, daemon=True).start()

    def _read_process(self) -> None:
        process = self.process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            self.messages.put(("log", line))
        exit_code = process.wait()
        self.messages.put(("exit", str(exit_code)))

    def _stop(self) -> None:
        process = self.process
        if process is None:
            return
        self.status_value.set("正在停止…")
        try:
            if os.name == "nt":
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        self.after(1500, self._force_stop_if_needed)

    def _force_stop_if_needed(self) -> None:
        process = self.process
        if process is not None and process.poll() is None:
            process.kill()

    def _drain_messages(self) -> None:
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "log":
                    self._append_log(value)
                    if "已连接并注册" in value:
                        self.status_value.set("已连接")
                    elif "连接中断" in value:
                        self.status_value.set("正在重连…")
                elif kind == "exit":
                    self._append_log(f"上位机已退出，退出码 {value}\n")
                    self.process = None
                    self.status_value.set("未连接")
                    self.start_button.configure(state=tk.NORMAL)
                    self.stop_button.configure(state=tk.DISABLED)
        except queue.Empty:
            pass
        self.after(100, self._drain_messages)

    def _append_log(self, text: str) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, text)
        line_count = int(self.log_text.index("end-1c").split(".")[0])
        if line_count > 2000:
            self.log_text.delete("1.0", f"{line_count - 2000}.0")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _open_config(self) -> None:
        path = pathlib.Path(self.config_value.get()).expanduser().resolve()
        if not path.exists():
            messagebox.showerror("文件不存在", str(path))
            return
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as error:
            messagebox.showerror("无法打开配置", str(error))

    def _load_settings(self) -> None:
        try:
            with SETTINGS_FILE.open("r", encoding="utf-8") as stream:
                settings = json.load(stream)
            self.host_value.set(settings.get("host", ""))
            self.token_value.set(settings.get("token", ""))
            config = settings.get("config", "")
            if config:
                self.config_value.set(config)
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    def _save_settings(self) -> None:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(
            json.dumps(
                {
                    "host": self.host_value.get().strip(),
                    "token": self.token_value.get().strip().upper(),
                    "config": self.config_value.get(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _close(self) -> None:
        self._save_settings()
        process = self.process
        if process is not None and process.poll() is None:
            try:
                if os.name == "nt":
                    process.terminate()
                else:
                    os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        self.destroy()


if __name__ == "__main__":
    AgentWindow().mainloop()
