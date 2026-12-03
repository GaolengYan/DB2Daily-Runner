# BD2 Daily Runner

当前流程运行在 Windows 的项目虚拟环境中，通过 USB ADB 操作已授权且解锁的手机。画面识别模板来自这台 Redmi 的 2400 × 1080 横屏截图。

## 运行流程

在项目目录的 PowerShell 运行所需命令。

```powershell
# 登录到主界面
.\.venv\Scripts\python.exe .\bd2_flow.py login

# 已在主界面时，打开每日结算
.\.venv\Scripts\python.exe .\bd2_flow.py daily

# 已在每日结算页时，返回主界面
.\.venv\Scripts\python.exe .\bd2_flow.py return-home

# 依次登录、打开每日结算、返回主界面
.\.venv\Scripts\python.exe .\bd2_flow.py login daily return-home

# 从游戏冷启动，依次跑通两段流程
.\.venv\Scripts\python.exe .\bd2_flow.py all --cold-start
```

`login` 沿用游戏当前账号会话。`--cold-start` 用于复验启动流程，会先重启游戏。默认等待时间为每段 120 秒，可以用 `--timeout` 调整。有多台在线设备时，用 `--serial` 选定手机。

## 步骤和结束条件

| 流程 | 识别到的画面 | 操作 | 下一步的条件 |
| --- | --- | --- | --- |
| 登录 | 启动时的 `PurchasingUnavailable` 提示 | 点「确认」关闭提示 | 重新识别标题页或当前画面 |
| 登录 | 标题页显示 `TOUCH TO START` | 点开始 | 等待载入游戏内画面 |
| 登录 | 镜中之战内的游戏画面 | 点右上角小房子 | 识别到主界面的「每日结算」入口后结束 |
| 登录 | 已在主界面 | 直接结束 | 保存主界面截图 |
| 登录 | 已在每日结算页 | 点左上角返回 | 识别到主界面后结束 |
| 每日结算 | 主界面 | 点左侧「每日结算」 | 识别到页面标题后结束 |
| 每日结算 | 已在每日结算页 | 直接结束 | 保存每日结算截图 |
| 返回主界面 | 每日结算页 | 点左上角返回 | 识别到主界面后结束 |

加载中会继续等待。点击后如果原画面持续存在，脚本会在该步骤设定的等待时间后重试一次。成功画面和游戏仍在前台时的超时画面保存在 `captures/`。

## 从每日结算返回主界面

1. 确认左上角显示「每日结算」标题。
2. 点击标题左侧的返回箭头。当前 2400 × 1080 横屏截图上的参考坐标为 `(258, 76)`，对应脚本中的 `RETURN_HOME`。
3. 等待主界面左侧重新显示「每日结算」入口，确认返回成功。

在每日结算页运行 `.\.venv\Scripts\python.exe .\bd2_flow.py return-home`，可单独执行这条返回路径并保存主界面截图。`login` 也会复用同一个返回步骤。

## 单独调整某一步

`bd2_steps.py` 定义每个点击步骤的触发画面、坐标和重试间隔。`FLOWS` 定义每条流程可用的步骤和目标画面。`bd2_flow.py` 根据当前画面选择该流程中的步骤，确认到达目标后才运行命令里列出的下一条流程。三个流程也可以分别调用 `login_to_home()`、`open_daily_collection()` 和 `return_home_from_daily()`。

## 画面识别与轮换背景

ADB 截图后，OpenCV 只在相应的按钮、标题或提示文字附近匹配小块模板。主界面使用左侧「每日结算」图标和文字的亮色轮廓，已用不同轮换背景的实机截图验证。游戏改版导致按钮样式、布局或分辨率变化时，可以更新 `assets/navigation/` 下的裁图和 `bd2_flow.py` 中对应的 `ANCHORS` 配置。
