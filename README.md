# 便签岛 · IslandNote

把一段常看的文字留在 Windows 主屏顶部。鼠标停在小胶囊上，便签自动展开。移开后会收起，点「固定」可以让它保持展开。

<img src="assets/preview.png" alt="WPF 版展开后的阅读清单，正文中的两个网址以薄荷绿下划线显示" width="466">

*WPF 版实测截图，使用示例文字。Python 版的按钮和布局略有不同。*

## 两种运行方式

两版均独立运行。选一个日常使用即可，同时打开会在屏幕顶部重叠。

| 版本 | 如何运行 | 环境 |
| --- | --- | --- |
| Python 桌面版 | 在项目根目录运行 `pythonw.exe python\IslandNote.pyw`，或用 Python 打开该文件 | Windows，带 Tk 的 Python。已在 Python 3.15 和 Tk 9 上测试，无需 pip 安装依赖 |
| C# / WPF 版 | 运行 `build.cmd`，然后打开 `bin\IslandNote.exe` | Windows 10/11，.NET Framework 4.8 系列与内置 C# 编译器 |

Python 版可以用指向 `pythonw.exe` 的 Windows 快捷方式启动，在其目标路径后加一个空格和用双引号括起来的 `IslandNote.pyw` 绝对路径。两版均无需管理员权限。

本机构建的 EXE 没有代码签名。Windows 智能应用控制可能会阻止其启动。可以使用独立的 Python 版，保留现有系统防护。详见 [Microsoft 对智能应用控制的说明](https://learn.microsoft.com/windows/apps/develop/smart-app-control/overview)。

## 日常使用

1. 在微信、浏览器或其他应用里复制文字，移到主屏顶部中间。
2. 点空白便签里的「粘贴剪贴板文字」。已有内容时，可从右上角「…」选择「从剪贴板新建」。
3. 在阅读模式下单击带下划线的网址。识别范围包括 `https://`、`http://` 和 `www.`。只有文字形式的网址可以识别，微信卡片需要先复制链接。
4. 点标题改名。点「编辑」可修改正文，按 Ctrl+Enter 或点「完成」回到阅读模式。编辑时自动保存。
5. 用「＋」新建便签，底部箭头切换。长文可以滚动，重新展开时会恢复阅读位置。
6. 右上角「…」可以删除当前便签、选择开机启动或退出。开机启动默认关闭，开启后只为当前 Windows 用户设置。移动程序前请关闭该选项，移动后再按需开启。

WPF 版还可拖动左上角的薄荷绿色图标调整横向位置，双击图标恢复居中。点击托盘图标可展开并固定。

## 数据与隐私

应用只在主动粘贴时取用剪贴板文字，不读取聊天数据库，不同步便签，不需要登录。打开链接会将对应网址交给浏览器。便签和备份均是本机明文文件，请妥善保管。

| 版本 | 数据路径 |
| --- | --- |
| Python 默认模式 | `%LOCALAPPDATA%\IslandNote-Python\notes.json`，备份在相邻的 `backup` 目录 |
| Python 便携模式 | 程序根目录下的 `data\notes.json`，备份在根目录下的 `backup` |
| WPF | `%LOCALAPPDATA%\IslandNote\notes.json`，另有上一次保存的 `notes.json.bak` |

两个版本的格式互相独立，可用「复制全文」和「粘贴」转移文字。备份时先退出应用，再复制对应的数据目录。仓库不包含个人便签和本机快捷方式。

### Python 便携模式与版本恢复

保留 python 目录内的 IslandNote.pyw 和 backup.py。在 python 目录的上一级创建 IslandNote.portable 标记文件，即可使用便携模式。切换前先退出程序并迁移原有的 notes.json。标记文件、个人数据和备份均已在 Git 中忽略。

- 首次保存时备份。之后在启动和每个整点检查，文件有变化才保存，每个自然小时最多生成一份自动备份。
- 「…」菜单提供「立即备份」「打开备份文件夹」「从备份恢复…」。恢复会替换全部便签，删除和恢复前会备份已保存的当前数据。
- 保留最近 60 个带时间戳的版本，手动和操作前的备份也计入。迁移原件 migration-original.json 和隔离的损坏文件不参与轮换。
- 主文件缺失或损坏时，会在启动时提示恢复最近可读的备份。拒绝恢复会退出程序，保留原文件。若要防止硬盘故障，请另将备份目录复制到其他设备。

## 测试与源码

从项目根目录运行以下命令。GUI 测试需要 Windows 桌面会话。

```bat
python -B -m unittest discover -s python -v
build.cmd test
```

- `python/` 包含独立的 Tk 应用和测试。使用临时目录、模拟剪贴板、浏览器和开机启动写入。
- `src/Island.xaml`、`src/Island.cs` 和 `src/Motion.cs` 负责 WPF 界面、编辑、悬停和窗口动画。
- `src/Links.cs`、`src/Storage.cs`、`src/Desktop.cs` 分别处理网址识别、原子存储和 Windows 集成。
- `tests/` 包含 .NET 链接、存储和窗口测试。窗口测试会把合成示例截图写入 `work/`，不会访问真实便签。若系统不允许运行未签名应用，独立测试程序也可能被阻止。
