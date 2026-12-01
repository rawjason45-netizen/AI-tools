# AI 用量监控

Windows 本地托盘工具，显示当前用户的 Codex 工作空间及 Google Antigravity 配额、重置时间。它是第三方工具，不隶属于 OpenAI 或 Google。

## 在另一台电脑上安装（也适用于让 Codex 协助部署）

1. 使用 Windows 10/11，安装 Python 3.10 或更新版本，并确保 Python Launcher `py` 或 `python` 命令可用。安装具有 Tk 支持的 Python（托盘小窗口使用 Tk）。
2. 下载或克隆本仓库，进入 `usage-monitor` 文件夹，双击 `安装依赖.bat`；它在项目内创建 `.venv` 并安装 Flask 和 Pillow（会尝试 `py -3` 或 PATH 中的 `python`）。也可在 PowerShell 中执行 `py -3 -m venv .venv`，然后运行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`。
3. 在**同一 Windows 用户**下安装并登录 Codex 和 Google Antigravity。Antigravity 用量需要该用户的 Google 登录凭据：按 [Google 官方 CLI 文档](https://antigravity.google/docs/cli-getting-started)安装 `agy`，运行 `agy` 并完成登录。应用会从 Windows 凭据管理器读取 `LegacyGeneric:target=gemini:antigravity`，不会从本仓库获取任何人的凭据。
4. 双击 `启动用量监控.vbs`，在托盘中打开仪表盘。也可在项目目录运行 `.\.venv\Scripts\python.exe tray_app.py` 查看启动错误。服务只监听 `http://127.0.0.1:18429`，浏览器和服务须运行在同一台电脑上。
5. Codex 工作空间通过默认 `~/.codex/auth.json` 和应用内绑定的工作空间识别。如需绑定其他工作空间，使用界面的绑定按钮并在浏览器完成登录。

请在自己的 Windows 桌面会话中运行程序；Codex 是协助安装的工具，不会把它所在的云容器变成你的 Windows 凭据管理器。Windows 的另一个账户、WSL、Linux 或远程容器无法直接读取当前用户的 Windows 凭据。不同 Antigravity 账户或 CLI 版本的凭据格式和可用额度可能不同，因此不能保证所有账户均兼容。

## 常见问题

- Antigravity 报凭据缺失或 HTTP 401/403：确认 `agy` 已在当前 Windows 用户下登录同一个 Google 账户，然后刷新。若仍失败，检查 Google 账户权限、代理和网络；项目依赖 Google 的 `v1internal` 接口，该接口及凭据格式可能改变。
- 仅有模型配额：某个汇总接口不可用时，应用尽力显示模型接口数据。标为“模型”的额度周期可能不是 5 小时；未返回的数值显示为空，不能视为满额。
- Codex 未登录：使用本机 Codex CLI 或桌面应用登录；当前实现读取文件形式的认证信息，不支持所有凭据存储方式。某些账户可能需要单独绑定工作空间。
- 无法启动：确认虚拟环境和依赖安装成功、端口 18429 未被占用，以及 Windows 有 Tk 支持。在终端启动以查看错误。

## 推荐与重置券

面板中的“当前”表示从默认 Codex 凭据文件识别的工作空间；它不一定反映其他独立 Codex 会话的选择。当前空间以蓝色、推荐空间以绿色突出，同时符合两种状态时同时标注。

完整面板推荐一个可见、已绑定且两种额度数据完整的 Codex 工作空间；标记为 Free 的账号或空间默认不参与推荐，套餐未知不视为 Free。它计算 5 小时和周额度各自的“剩余百分比 ÷ 距重置小时数”，选取其中较小值作为分数，距重置不足一小时按一小时计算；分数最高的空间优先，分数相同时比较较低的剩余百分比。已触达限额、已过重置时间但尚未更新或缺失数据的空间不参与。该建议假设各工作空间的百分比可比，不代表不同套餐的绝对可用量；Antigravity 与 Codex 的额度不直接比较。

点击工作空间的重置券数量查看接口提供的各张有效期；极简面板展示各空间已知的最近到期时间。接口可能不可用、缺少到期字段或只返回部分明细，此时显示未知或以星号标明不完整，不推测到期日。所有时间以运行设备的本地时区显示。程序仅查询券，不会自动使用券。

## 数据和安全

项目直接向 Google 和 OpenAI 请求用量数据。登录凭据存放在 Windows 凭据管理器、`~/.codex` 或本项目运行生成的 `profiles/` 中；`profiles/`、`settings.json` 和虚拟环境均不属于源码，已由 `.gitignore` 排除。不要上传、分享或提交凭据、日志和本机设置；Git 忽略规则对已经追踪的文件无效。发布前检查 Git 暂存内容和历史，确认不含密钥。如果凭据曾经提交或上传，删除文件并不足够，应撤销或重新登录受影响账户。

服务限制 Host 和 Origin，并使用每次启动随机生成的请求令牌保护修改接口；它不是多用户网络服务，不要对外暴露端口。本地同用户下具有进程或文件访问权限的其他程序仍可能访问用户数据。代理可见目标连接信息，只有信任代理及其证书时才使用它。

## 开发和测试

`py -3 -m unittest discover -s tests -v` 运行离线模拟测试，不读取真实凭据。接口测试不等同于对其他账户或全新 Windows 机器的端到端验证。
