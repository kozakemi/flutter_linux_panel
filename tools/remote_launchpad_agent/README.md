# Remote Launchpad Python 上位机

1. 创建虚拟环境并安装依赖：

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   如果系统没有 Tkinter，Ubuntu/Debian 可先安装 `python3-tk`。Windows 和
   Python.org 提供的 macOS Python 通常已经包含 Tkinter。

2. 复制 `config.example.json`，修改图标、命令和工作目录。图标支持
   PNG、JPEG 或 WebP，单个文件不能超过 512 KB。相对图标路径以配置文件
   所在目录为基准。

3. 启动图形界面：

   ```bash
   .venv/bin/python gui.py
   ```

   在界面中填写开发板 IP 和 4 字符令牌，选择配置文件，然后点击
   “连接开发板”。界面会显示即将注册的按钮、连接状态和运行日志，并记住
   上次使用的地址与配置。

也可以不使用图形界面，直接运行命令行版本：

   ```bash
   .venv/bin/python agent.py \
     --host 192.168.1.100 \
     --token ABCD \
     --config config.json
   ```

上位机只会执行配置中声明的参数数组，不接收开发板传来的任意命令。电脑断开
后，已经注册的图标会保留在开发板 Launchpad 中并显示为灰色；上位机重连后
自动恢复。
