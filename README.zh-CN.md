# Nortivation 中文上手指南

**[下载 Mac 或 Windows 安装包](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest)** · [下载源码 ZIP](https://github.com/Daniel-Chen-The-Creator/Nortivation/archive/refs/heads/main.zip)

这是一个单人、本地部署的大学学习网站。界面采用英文，默认多伦多时区。桌面安装包已内置 Python 和运行依赖。课程、手动任务、周历和专注计时器都可以离线用。

**v0.17.1 测试分支** · 在 **Today → Focus timer** 点 **History** 旁边的小窗图标即可使用。点 **Pause** 暂停，点 **Finish** 保存并结束。关小窗会继续计时。[图文说明](docs/floating-timer.md#中文快速上手) · [Linux 测试包](docs/linux.md) · [更新记录](CHANGELOG.md)。下方下载链接仍指向已公开的正式版。

## 推荐使用桌面安装包

只需从 [Releases](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest) 下载与你的电脑匹配的一个文件。安装后无需另外安装 Python、VS Code 或 Git。

| 电脑 | 下载与安装 |
| --- | --- |
| Mac，M 系列芯片 | 打开 [Apple Silicon 版](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-macOS-Apple-Silicon.dmg)，把 Nortivation 拖入 Applications。 |
| Mac，Intel 处理器 | 打开 [Intel 版](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-macOS-Intel.dmg)，把 Nortivation 拖入 Applications。 |
| Windows x64 | 运行 [Windows 安装程序](https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest/download/Nortivation-Windows-x64-Setup.exe)，安装完成后从开始菜单打开。 |

Mac 在苹果菜单的“关于本机”里查看芯片。当前安装包未经 Apple Developer ID 签名和公证，也没有 Windows 发布者证书，系统可能会提示或阻止启动。请核对发布来源与 SHA256SUMS.txt，也可使用下方的源码方式。

1. 升级前先退出旧程序，使用 Mac 后台自启的用户需要先停用旧服务。桌面版沿用原有本地数据库。若原来在项目里配置过 `.env`，请先核对并仅将需要的设置放入 `~/.nortivation/.env`，切勿分享。
2. 打开 Nortivation，默认浏览器会自动进入[学习网站](http://127.0.0.1:8765)的 **Today**。首次使用可以点 **Import** 导入课表，或点 **Add task** 输入任务标题，无需登录。
3. 关掉浏览器标签页后，保持电脑唤醒并最小化小窗口即可继续提醒。点 **Open planner** 重新打开网页。点 **Quit** 或关闭小窗口会停止同步和提醒。
4. 要卸载时先退出程序。Mac 从应用程序中移除，Windows 在设置的已安装应用中卸载。卸载会保留个人数据。

## 从 v0.10.0 升级

如果使用 v0.10.0，请先退出旧版，备份个人数据目录，按上表手动安装最新版。自 v0.11.0 起，桌面版每次启动和运行期间每 12 小时检查一次 GitHub 正式版。打开 **Settings → Desktop updates** 可手动检查。阅读说明，保存工作并暂停计时，确认安装后才会下载并重启。

Mac 建议使用可写的 Applications 文件夹，Windows 使用默认的个人安装目录。自定义目录、只读位置或源码版需要手动升级。应用内升级会核对 GitHub 文件摘要和 SHA256SUMS.txt，退出旧服务，在个人数据目录的 `backups` 下备份数据库，并用临时数据测试新版启动。安装或启动自检失败时，程序会尝试恢复旧版。断电等意外可能需要手动恢复。备份包含私人数据，请勿分享。

## 查看某一节课

1. 打开 **This week**，在 **Week** 或 **Agenda** 点一节课，查看时间、原教室、课堂主题、阅读、准备事项、要带的东西，以及从当天起两周内最近的六项未完成作业。停课、换教室、改时间或小测请点 **Original** 核实。无法确定日期或班号时看 **Course updates → Check**。
2. 展开 **Add notes or analyze course material**，可以直接手写和保存笔记。点 **Use class notices** 选用匹配的公告摘录，**Get syllabus** 从已连接的 Canvas 获取可用大纲，**Add PDF** 在本机读取可选中文字的 PDF，文件不超过 6 MB，最多取前 40 页。还可粘贴每周安排。请核对周次、日期和班号。
3. 点 **Preview AI request** 查看日期、周次和文本。删掉个人信息和禁止分享的内容。可以使用已授权的 ChatGPT 套餐，也可以通过自己安装的 Codex CLI 发送，或点 **Copy request** 手动使用。核对引文后点 **Append to notes → Save notes**，只保存这一节的笔记。

## 用源码 ZIP 启动（首次需要联网）

1. 安装 [Python 3.12](https://www.python.org/downloads/)，也支持 3.11 和 3.13。将压缩包解压，把 Nortivation 文件夹放到固定位置。
2. 双击 `Nortivation.command`。如果 Mac 无法直接打开启动文件，在终端输入 `cd `，留一个空格，将 Nortivation 文件夹拖入终端，按回车。再运行 `sh start.sh`。
3. 启动完成后会自动打开网站。如未打开，请访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)。请使用这个完整地址。在 **Settings** 可以切换校园时区。
4. 首次打开会进入 **Today**。以后重复第 2 步即可。按 Control+C 停止服务。已有 Git 版本可先停服，在项目文件夹运行 `git pull --ff-only`，然后 `sh start.sh`。升级会保留本机数据。

Windows 用户可安装带 Python Launcher 的 Python，运行 `start.cmd`。Linux 用户可使用与 Mac 相同的启动命令。

## 从旧版升级

先停止旧服务。如果你是在 Mac 上通过 HTTPS 克隆的项目，打开原项目文件夹，在 `main` 分支运行以下命令。

```sh
git remote set-url origin https://github.com/Daniel-Chen-The-Creator/Nortivation.git
git pull --ff-only
sh start.sh
```

目录名可以保留。使用 ZIP 时请在单独的文件夹解压，保留你本机的 `.env` 配置。启动后刷新原来的网页。

新安装默认使用 `~/.nortivation`。如果新目录还没有数据库，程序会直接沿用 `~/.northweek/planner.sqlite3`，保留原有课表、任务、计时和连接配置。两个数据库都存在时优先使用新目录，不合并或移动数据。自定义路径 `NORTIVATION_HOME` 优先于旧的 `NORTHWEEK_HOME`。已有的 Mac 钥匙串条目在更换前继续使用原名称。

如果以前启用了 Mac 登录自启，先运行 `python3 mac_background.py remove` 移除旧启动项。新版手动运行成功后，按 Control+C，再用 `python3 mac_background.py install` 重新启用自启。

## 打开后就能使用

在 **Today** 查看当天日程和计时器，在 **This week** 安排一周的学习，在 **Tasks** 搜索和筛选全部任务。

- 尚未保存课表时，**Today** 会显示 **Import**。也可以随时从 **This week** 或 **Settings → Timetable & data** 点 **Import**。核对导入结果后点 **Save timetable**。
- 在 **This week → Your courses** 点课程名，就能直接为这门课加作业。也可以输入“机器人项目”“读书”等自定义名称，点 **+** 添加。铅笔可以改自定义名称。**Remove** 只从列表移除，保留课表、任务和计时记录。重新添加同名课程即可恢复。
- 在 **This week** 展开 **Add an assignment**，选择课程或 **Personal · no course**，填写名称，核对截止时间、预计用时和优先级。没有截止时间可以选 **No deadline**，然后点 **Add assignment**。
- 点 **Add task**，只填标题就能保存，其余信息可以稍后再补。要安排学习时段，在 **This week** 点周历空白格，或在 **Agenda** 点日期旁的 **+**。学习时段和截止日期可以不同。
- 在 **This week** 的周历旁可以看到 **My tasks** 和任务建议，窄屏时它们在周历下方。点 **Quercus suggestions** 中的作业卡即可加入 **My tasks**，也可以直接在这里输入目标。手动添加的目标和日历安排会自动加入。要选其他任务，先切到目标周，再去 **Tasks** 点任务旁的 **+**。
- 把鼠标移到 **My tasks** 里的卡片上，点击 **×** 可移出当周。键盘用 Tab 可以选到这个按钮，触屏上会一直显示。移出时会取消当周尚未开始的对应自动排程，原任务、截止提醒、手动安排的时间、其他周的选择和计时历史都会保留。正在运行的计时器需要自行暂停或结束。
- **Focus timer** 只在 **Today** 显示，尚未开始计时时也会保留在这里。内置背景按校园时区的月份自动切换，3–5 月为春季，6–8 月为夏季，9–11 月为秋季，12 月至次年 2 月为冬季，无需联网。切到 **This week** 会隐藏计时器，正在进行的计时不会中断。回到 **Today** 就能看到累计时间。
  - 下拉箭头只列出按校园时区计算的本周已选且未完成的任务，翻看其他周不会改变这个列表。点放大镜可按任务名或课程名搜索，回车选择第一项。选择任务或 **General study** 后点播放键开始计时。**Pause** 暂停，**Resume** 继续，**Finish** 结束，**History** 可以改时间或删记录。关网页、电脑休眠也计时，离开前请暂停。完成或删除任务会结束这项计时，保留已记录时间。
- 在 **Settings → Quercus / Canvas** 点 **Sync now** 可手动同步。连接已暂停时，点 **恢复同步**。

## 查看和生成周计划

1. 打开 **This week**，用左右箭头翻周。也可以展开周历下方的 **Study plan**，在 **Starting** 选择日期。任务和计划会切换到该日期所在的周一至周日。
2. 点周数或 **Set term** 可填写学期起止日期、提前设定下学期或跳到已设学期。导入课表时请核对第一天。开学当周是第 1 周，之后每周一加一，阅读周照常计数。替换课表时会保留往期学期日期，重复上课时间只来自当前课表。
3. 在 **My tasks** 选好本周任务，展开 **Study plan**，点 **Generate plan**。没有已保存的计划时，计划卡默认收起。系统只为当周选中的未完成任务生成学习时段。本地排程无需登录。它先看截止时间，同一截止时间优先安排高优先级任务。已有计时和手动安排的时段会抵扣预计时长。没有填写预计时长且未排时间的任务默认安排 1 小时。
4. **Availability** 可以设置每天最多学几小时及允许的起止时间。默认每天 2 小时，可在早 8 点至晚 10 点之间安排，设为 0 表示休息。每段最多 60 分钟，下一段自动安排的学习至少间隔 15 分钟。系统会避开课程、固定任务和已过去的时段。黄色提示列出排不下的任务和所需时间。
5. 点学习块可打开任务。要给本周任务计时，请回到 **Today**。**Regenerate plan** 只重排所选周接下来的学习块。**Availability → Clear upcoming study blocks** 可以取消本周剩余的自动安排，保留手动时段、任务和计时。过去的周可以回看已保存的计划，未生成过的计划无法补回。右上角箭头可收起计划卡。

计划用时包括固定时段和自动安排的学习块。要获取未来七天的 ChatGPT 建议，可以从 **Tasks** 或 **This week → Study plan** 打开 **AI planner**。

## 可选登录

**Settings → Sign in** 支持自己的 ChatGPT 或 Google 账号。每台电脑的数据独立。登录用于确认身份，所有人共用同一台电脑上的一份本地数据。退出账号不会锁住日历或清除学习记录，也不会断开另行授权的 Gmail、Canvas 或 Codex。请使用自己的操作系统账户。

- **Continue with ChatGPT** 走[官方开源应用授权流程](https://developers.openai.com/siwc/token-sharing-open-source)。选择 **Sign in only** 只确认身份。要让 AI 帮你学习，还需允许使用自己的 ChatGPT 套餐。退出登录会删除本地的套餐令牌并关闭自动课程分析。如果远程撤销失败，请在 ChatGPT 中检查授权。

- **Google sign-in** 只用来验证邮箱。已配置的电脑可直接点 **Continue with Google**，首次配置见下方「提醒和 Gmail」。仅使用课表、Quercus 或 Mac 自带邮件提醒时，可以跳过 Google 登录。

分享时直接发本指南顶部的公开下载链接。请勿发送已经配置过的文件夹、密钥、个人课表或数据库。

## 导入课表

在 ACORN 的 Timetable & Exams 页面打印每周课表并保存 PDF。一次导入一个学期，使用可选中文字、带英文星期标题的课表，文件不超过 6 MB 和 8 页。扫描图、单独考试安排、其他学校的 PDF 和特别复杂的重叠排版可能识别不全。其他学校可下载 CSV 模板或手动填写。

- 点 **This week → Import → Choose file**，导入后先核对课程、班号、教室和时间。自动填写的学期日期仅为月份范围，请按学院校历填写第一天和最后一天。
- **Week 1** 从第一天所在周的周一算起。隔周实验课必须按课程大纲选 **Weeks 1, 3…** 或 **Weeks 2, 4…**。遇到 Reading Week 和节假日，在 **No classes on** 输入用英文逗号分隔的日期。跳过日期不会改变单双周顺序。
- 点 **Save timetable** 保存。点击某一天的日期查看课程和当天截止任务。需要修改时打开 **Settings → Timetable & data → Edit classes**。**Agenda** 适合小屏浏览。
- 网站只保留一份当前课表。换学期前可以用 **Export .ics** 导出上课安排和有日期的未完成任务。它是一次性快照，重复导入其他日历可能产生重复事件。

## 连接 Quercus

**Mac 和 Windows 安装版从 v0.16.1 起**，打开 **Settings → Quercus / Canvas** 即可设置，无需另装插件、Python 或运行脚本。

- **已有连接显示 Paused**　点一次 **Resume sync · 恢复同步**。如 Mac 提示，请允许访问钥匙串。等到 **Last successful sync（上次成功同步）** 时间更新，就能确认同步成功。**暂停同步** 会保留任务。同一电脑正常更新后会记住你的选择。
- **第一次使用**　点 **登录并同步日历**，在单独打开的 Chrome 或 Edge 窗口登录学校账号。保持设置窗口打开。助手会在识别到的 Quercus 日历页面打开 Calendar Feed，验证日历后在本机保存私人链接。点取消或关闭设置即可停止，15 分钟后自动超时。
- **只有 Safari 或没有自动识别**　点 **使用日历链接 → 打开学校日历**，在 Calendar Feed 复制个人 .ics 链接，粘贴回设置，点 **连接日历**。私人链接相当于密码，请勿截图或分享。
- **学校提供完整授权**　点 **使用学校账号登录**。已订阅日历时，这个入口位于“管理连接”下。若登录到不同账号，原连接会保留。只有确定要换日历时才移除原连接，移除会清除对应的同步事项。
- 保持桌面程序运行才能定期更新。断网会自动重试，授权过期或被学校撤销时仍需本人重新授权。

订阅模式把日历事件的开始时间当作任务时间，全天事件按当天 23:59 处理。可能包含普通活动，不能判断是否提交，也无法覆盖未写截止时间的作业或循环规则事件。请以学校系统为准。

**完整 API 模式**需要学校批准的 Canvas OAuth Developer Key，且学校允许本机回调。将 `.env.example` 复制成 `.env`，填写 `CANVAS_CLIENT_ID` 和 `CANVAS_CLIENT_SECRET`，按英文 README 中的回调地址和两个只读权限配置，重启后点击 **使用学校账号登录**。其他学校修改 `CANVAS_BASE`。非 Canvas 学校可尝试在 `CALENDAR_FEED` 填入可信的 HTTPS 直连日历地址。API、界面订阅、配置文件订阅按上述顺序优先使用一种。

### 确认同步成功

- 在 **Settings → Quercus / Canvas** 查看上次成功同步时间，点 **Sync now** 手动检查。API 模式下能看到课程数、作业数和未完成数。没有发布作业的在读课程也会出现在 **Your courses**。
- **This week → Quercus suggestions** 按已同步的 Canvas 作业生成。保存课表后，只推荐与该学期和课程相符、在所选周截止的未完成作业。符合条件的无截止日期作业会在最近一次同步所在周推荐。没有课表时，只根据明确的截止日期推荐。单独订阅日历无法提供作业状态。全部任务仍可在 **Tasks** 查看，未选作业的截止提醒也会保留。同一账号重新同步时会保留已选作业所属的周。
- 点作业查看 Canvas 返回的提交状态。缺少数据时显示 **Unknown**。已完成的作业在 **Tasks → Done**。点 **Save estimate & priority** 可给同步作业设定本地预计用时和优先级，再回 **This week** 生成学习计划。勾选完成不会替你向学校提交作业。
- 公开版使用学校授权或日历订阅。不要向同学索取个人 Token。作者自测入口默认关闭，仅供开发者本人在本机测试，详见[安全说明](SECURITY.md#quercus-developer-testing)。

## Mac 上恢复作者本人的 Quercus 开发测试连接

普通用户应使用学校批准的 OAuth 或私人日历订阅。以下步骤只适用于作者本人在 `https://q.utoronto.ca` 测试已授权的账号。

若安装版已保存本人的钥匙串连接，在 **Settings → Quercus / Canvas** 点 **恢复同步**。应用只会重新核对同一账号，不开放新令牌入口。手动暂停可撤销这项许可。明确关闭、临时会话、过期、撤销或学校地址不匹配时无法直接恢复。

以下为源码启动或原始开发环境的排查步骤。

1. 在 **Settings → Quercus / Canvas** 确认当前是安装版还是源码版。8765 端口只能运行一份服务。请在安装版小窗口点 **Quit**，或在运行源码的终端按 Control+C。若之前用项目安装了登录启动项，请在旧项目目录运行 `python3 mac_background.py remove` 先停用。刷新浏览器不会重载配置。
2. 只在个人 Mac 的 `~/.nortivation/.env` 中保存一行非机密开关 `NORTIVATION_QUERCUS_DEV=1`，目录应为本人所有，文件权限建议为 600。不要复制整个项目配置或把令牌写进文件。检查终端和项目里新旧开关是否明确关闭。默认目录的 Mac 源码版在未设开关时，只可恢复已经记住的同一钥匙串连接，不能通过这条路径添加或更换令牌。
3. 从 Applications 重新打开安装版，核对 **Last successful sync** 确实更新。钥匙串锁定时解锁后点 **Sync now**。临时会话在重启时结束，过期或被拒绝时需在原测试环境更换授权。403 需检查课程权限，429 或断网会自动等待后重试。要关闭测试，先暂停已启用的连接，再将各处开关明确设为 0 并重启。断开 Canvas 会移除其缓存任务。已采纳的邮件任务会保留本地记录。

## 在日历上看老师的通知

1. 先保存本学期课表，核对开学日期、班号和单双周。连接有相应权限的 Quercus API 后，点 **Settings → Quercus / Canvas → Sync now**，稍等后台检查。仅用 `.ics` 订阅无法获取公告和课程正文。
2. 点 **This week → Course updates**，或在 **Week / Agenda** 里点有标记的课。**Change** 表示可能停课或改期，**Topic** 是授课内容，**Prepare** 是课前准备。普通公告按发布日期显示。只有日期、无法对应具体课节的标记会出现在 **Notes** 行。
3. **All** 可查看其他周，**Check** 集中显示需要核实的内容。点 **Open original on Canvas** 核对老师原文和班号。可修改建议标题后将任务加入该周。标记不会自动删课、改学习计划或更改导出的日历。变动邮件需单独开启。
4. 用 **Hide note** 隐藏单条标记。在设置的 **Course updates** 下可恢复、查看读取失败的栏目，或单独关闭标记。重新保存课表或修改时区后会清除缓存及隐藏记录，重新匹配。

默认每轮同步检查近 28 天的可见公告，约每 15 分钟检查一次 Modules 及其条目标题和 Pages 正文。权限、限流、休眠及网络会影响刷新。显示 **Saved** 时为旧记录，暂不附到课节。每门课的每类来源最多检查 350 份内容、保留 120 条标记。长文和复杂表格可能只识别一部分。

本地英文规则按课程代码、LEC / TUT / PRA、日期和教学周匹配。公告里的 “this week” 以学校时区的发布日期为准。第一周从开学日所在周的周一算起。明确写了 “No tutorial this week” 或指定周的 Tutorial 栏写了 “None” 才可能提示变动。空白、缺少资料不会被当成停课。附件、图片和校外工具不在读取范围内。**是否去上课请以老师原文为准。**

学校 OAuth 需要先批准[英文说明中的四项额外只读权限](README.md#course-updates-on-your-calendar)，在本机 `.env` 加入 `CANVAS_COURSE_UPDATES=1`，重启并重新授权。原有授权不会自动扩权。作者本人已启用的 Quercus 开发测试连接默认检查这些栏目，受账号实际权限限制。

## 把 Outlook 课程通知放进周计划

桌面版只监听本机的 `127.0.0.1:8765`。手机不能从这个地址访问电脑上的应用。

### 从 OneDrive 自动导入

**从 v0.16.0 起支持快速设置**　已有正常运行的流程可直接沿用。首次设置无需另装 Python、Node、运行脚本或给 Nortivation 注册微软应用。

1. 打开 **Settings → Outlook · Course mail → Quick setup · 快速设置**，在电脑同步的学校 OneDrive 里选择或新建一个未共享的专用文件夹。建议设为“始终保留在此设备上”。
2. 选择保存哪些新邮件，点 **继续前往微软**。能识别的网盘会自动填入路径。本机会开始检查该目录的 `.eml`，包括已有文件。已连接的目录会保留筛选和暂停状态。
3. 在新开的 Edge 或 Chrome 窗口登录学校账号。助手会在能识别的 Power Automate 导入页自动选好流程包。首次如需绑定，请为 **Office 365 Outlook** 和 **OneDrive for Business** 选择同一学校账号并分别保存。保留 **Create as new**，点一次 **Import**，确认流程已开启。

流程只保存 Outlook 明确标为无附件的收件箱新邮件原件。选择全部发件人也会保存私人邮件。请遵守学校的导入、连接器和数据政策。收到文件后，在 **Notifications → Review** 核对建议。若要停止云端保存，请在 Power Automate 中关闭流程。

**更多选项**　未识别导入页、没有可用的浏览器或学校只允许 Solutions 时，可从 **更多选项 → 中文配置** 使用已有的中英文工具和两种流程包。自定义 ZIP 含邮箱筛选及目录，请妥善保管。两个通用包都不限发件人。详见[模板和权限说明](integrations/power-automate/README.md)。

<details>
<summary>手动搭建流程（可选）</summary>

1. 在学校 OneDrive 创建私有文件夹 `Nortivation-Inbox`。让 OneDrive 客户端把它同步到电脑，右键选“始终保留在此设备上”。不要选整个网盘或共享目录。
2. 在 Power Automate 新建 **Automated cloud flow**，触发器选 **Office 365 Outlook → When a new email arrives (V3)**。选择实际收件文件夹，在 **From** 填教师或助教的完整邮箱，多个地址以英文分号分隔。建议先用自己的地址和无敏感信息的测试邮件验证。
3. 导出会复制完整邮件，可能包含附件。建议加 **Condition**，仅当 **Has Attachments** 为 false 时继续。在该分支添加 **Office 365 Outlook → Export email (V2)**，**Message Id** 选触发器的 **Message Id**。避免选到 Internet Message Id。
4. 添加 **OneDrive for Business → Create file**，选择刚建的文件夹。**File Name** 在表达式栏填 `concat(guid(), '.eml')`。**File Content** 选上一步 **Export email (V2)** 的二进制 **Body**。选成触发器的 HTML 正文会导致文件无法解析。保存流程并测试。
5. 在 Nortivation 打开 **Settings → Outlook · Course mail → Other options → Choose OneDrive folder**，选本机同步目录，点 **Start folder sync**。默认检查该目录已有及新增的 `.eml`。可以添加课程或机会来源，仅处理符合规则的发件人和主题。应用内的 **Set up Power Automate** 随时可查。
6. 电脑唤醒且程序运行时约每 20 秒检查一次，关闭浏览器标签页也能继续。重新打开程序会补查。OneDrive 和云端流程可能有额外延迟。到 **Notifications → Review** 与原邮件逐条核对，确认后再加入本周计划。

</details>

**排查方法**　先检查 Power Automate 的运行历史，再确认本机文件夹里有可离线打开的 `.eml`，最后点 **Check now**。程序只读顶层的普通文件，跳过子目录、链接、超大文件、受保护或无法解析的内容。每个文件最多 8 MB，正文最多 48,000 字符。`.msg` 不能靠改后缀转换。没有识别到事项时可以手动粘贴必要文字。如果学校禁用云端流程，可在政策允许时手动放入从 Outlook 下载的 `.eml`。

**暂停和断开**　**Pause folder** 暂停本机检查。**Manage folder → Disconnect folder** 清除本机文件夹设置及相关邮件证据，保留已采纳任务、计时记录和磁盘原文件。更换目录或来源规则会重新扫描。要停止云端导出，还需在 Power Automate 中关闭对应流程。

### 先用一条通知试试

在 **Settings → Outlook · Course mail → Paste a course email** 选择课程、班次和原始发送时间，只粘贴新通知，点 **Find items**。无需 Microsoft 应用、Quercus 或 AI。粘贴的内容都要人工核对。没有课表也能确认带日期的任务。只有能在有效课表中定位的课次才有标记。

例如，2027 年 1 月 11 日上午 9 点收到「周四 TUT0101 改到 BA 1200，作业延期至周五 17:00」。选择多伦多校区的 ABC123，核对 1 月 14 日周四的班次和教室，给第 2 条建议补上作业名称。1 月 15 日 17:00 对应 22:00 UTC。周五的其他班次不受影响。

### 连接自己的 Inbox

1. 打开 **Settings → Outlook · Course mail → Connect Outlook**。仔细阅读权限说明。`Mail.Read` 允许读取本人邮箱。发件人、课程和时间过滤由 Nortivation 在本机执行。只有你点 **Continue with Microsoft** 才会打开微软登录页。
2. 登录后点 **Manage sources**，选最近 1、7 或 30 天，默认 7 天。填写教师或助教的完整发件地址、课程和适用班次，点 **Confirm sources**。首次确认前不会读取信箱。需要招聘、科研或奖学金通知时，单独开启 **Include Opportunities**，指定来源，可用逗号分隔关键词。机会不会写入上课日历或自动申请。
3. 确认 **Last successful sync** 时间已更新。应用运行、电脑唤醒时大约每 5 分钟检查一次。可手动 **Sync now** 或 **Pause**。暂停会保留到下次启动，点 **Resume** 后继续。第一次登录被学校限制时，联系管理员或改用粘贴。
4. 点对应的课次标记，或在通知区进入 **Review**，按课程、类型、日期和状态筛选。核对原值、修改内容和短证据。原始邮件可用时点 **Open in Outlook**。标记不会改写课表。含糊的建议先 **Edit & confirm**。与 Quercus 时间冲突时选择保留学校截止时间或采用本地值。确认后只影响本机。
5. 在 **This week → Study suggestions** 点 **Add to this week**。任务会加入当前浏览周的 **My tasks**。按校园时区计算，本周已选且未完成的任务会出现在 **Today → Focus timer**。跨周选择保留真实截止时间。点 × 只取消该周的选择，任务和计时历史仍在。忽略、恢复和撤销确认可在 **Review** 的详情中完成。

### 发行方一次性配置

1. 在 [Microsoft Entra 管理中心](https://entra.microsoft.com/) 的 **App registrations** 新建应用。默认选择任意组织目录中的工作或学校账号。只有同时注册支持个人 Microsoft 账号时，才打开个人账号选项。
2. 在 **Authentication → Add a platform → Mobile and desktop applications** 添加 `http://localhost`。MSAL 使用临时端口、授权码和 PKCE。原有站点和其他登录回调仍使用 8765。
3. 在 **API permissions** 删去默认的 `User.Read`，只保留 Microsoft Graph 委托权限 `Mail.Read`。由 MSAL 管理身份和离线范围。无需创建客户端密钥。学校可能限制用户同意，不能假定多大已批准。
4. 复制 **Application (client) ID**。发行方构建时在环境中设置 `NORTIVATION_BUILD_OUTLOOK_CLIENT_ID`。若支持个人账号，再设 `NORTIVATION_BUILD_OUTLOOK_PERSONAL=1`。已预设的安装包可直接登录。
5. 单机调试时把公开 ID 设为 `NORTIVATION_OUTLOOK_CLIENT_ID`，个人账号另设 `NORTIVATION_OUTLOOK_PERSONAL=1`。源码版读取项目 `.env`，安装版读取 `~/.nortivation/.env`。本机 ID 优先，显式留空会禁用预设。完全退出再启动生效。Outlook 与 Quercus 开发开关相互独立。

### 隐私、恢复和断开

- 仅对匹配的 Inbox 项读取正文，不下载附件、不改已读状态、不发信、不设置自动转发规则。邮件证据和本地采纳的私有信息默认不会进入 Gmail、Apple Mail、浏览器推送、自动 AI 分析或日历导出。原有 Quercus 通知仍可使用学校提供的标题和时间。
- **Morning brief in Notifications** 在校园时间 07:00 到 13:00 前、一次完整同步后显示，每个账号每天最多一次。包括当天上课变化、未来 72 小时截止、待审核冲突和可选机会。应用关闭或休眠时无法实时通知。
- **Mail summaries** 默认关闭。需要另行启用并连接 ChatGPT 套餐。点 **Summarize** 逐条预览脱敏片段，确认内容适合分享后再点 **Send excerpt to ChatGPT**。脱敏可能遗漏个人信息。草稿只能辅助核对。模型不可用时可继续本地处理。
- 遇到限流时等到提示时间。分批同步中断会从已保存的页面继续。达到 5,000 条、游标反复失效或单封过大时，缩短日期范围并选 **Rebuild Inbox from this range**。换学期或时区后重新确认来源。修改过滤范围或重建会清理原有 Inbox 建议和证据。
- macOS 使用钥匙串保护缓存密钥，Windows 使用 DPAPI。无法安全保存时仅在本次进程有效，重启后需重新连接。普通数据库仍有课程、短证据和任务，请保护个人目录与备份。未采纳材料默认保留 30 天。
- **Privacy & access → Clear saved mail details** 清除含手动粘贴在内的建议和证据并暂停同步。**Disconnect** 停止本机访问，移除该账号的凭据、来源、游标和邮件证据，保留粘贴内容、已采纳任务和计时历史。若清理失败，解锁后点 **Retry cleanup**。如需在微软端撤销授权，学校账号前往 [My Apps](https://myapps.microsoft.com/) 管理该应用的权限，个人账号前往[应用和服务](https://account.live.com/consent/Manage)。组织统一授权需联系管理员。

详见[数据流、离线示例与官方资料](docs/outlook.md)。

## 提醒和 Gmail

首次同步会建立现有作业清单，以后发现新增任务或截止日期变化时提醒。距离截止不超过 72 小时且仍未完成的任务会触发一次提醒。首次导入或恢复运行时也会检查。点击铃铛查看记录。浏览器通知在 Settings → Study reminders → Enable alerts 开启，需要页面保持打开。

默认每轮同步完成后等 60 秒再次检查，页面约每 15 秒刷新。学校缓存、网络、休眠和接口故障都会造成延迟，无法保证发布同秒送达。保留 Quercus 自带通知，别关闭重要课程的官方提醒。

**在 Mac 上收邮件最简单的方法**是使用系统自带的「邮件」App。可使用已经添加的 Gmail 地址，无需在 Google Cloud 创建应用。

1. 若还没有邮箱，先在 Mac 的「邮件 → 添加账户」里登录自己的邮箱。
2. 在 Nortivation 点 **Settings → Study reminders → Use Apple Mail**，根据系统提示允许控制「邮件」。选择自己的地址，点 **Enable email reminders**。
3. 点 **Send test email** 后查看收件箱、已发送和发件箱。邮件由本机「邮件」App 处理，发送请求成功不代表已经送达。系统拒绝权限时，可在「系统设置 → 隐私与安全性 → 自动化」检查启动 Nortivation 的程序。切换到后台自启后可能需要重新授权。
4. 可以关掉网页，保持电脑唤醒、本机服务运行。邮箱只接收开启后新产生的提醒。点 **Disconnect** 停止后续邮件，原有课程和任务保留。

**需要 Google 登录或使用 Gmail API 直接发信时**，首次配置一次即可。公开下载包不含客户凭证。

1. 在 [Google Cloud](https://console.cloud.google.com/auth/clients) 选择自己的项目，按页面提示设置受众，测试模式下添加自己的邮箱。要让 Gmail API 发信，还需在同一项目中[启用 Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com)。
2. 选择 **Create client → Desktop app**，命名 Nortivation，下载 JSON 文件并保存在项目文件夹外。桌面客户端免填回调地址。
3. 只登录就点 **Settings → Sign in → Google sign-in**。需要邮件提醒就点 **Settings → Study reminders → Set up Gmail**，Mac 上是 **Google setup**。选择或拖入 JSON 文件后，网站会直接跳转到对应的 Google 授权页面。两种用途独立，只有邮件提醒才会请求发信权限。测试授权到期后可重新连接。
4. 以前配置的 Web 客户端及本地 `.env` 仍然可用，回调地址见英文 README。如需更换导入文件，先断开 Gmail，再点 **Settings → Google settings → Forget imported Google file**。撤销 Google 账号授权需在 Google 侧操作。

Mac 用户可选登录后自启。先把项目放在 `~/Projects/Nortivation` 等稳定位置，运行一次 `sh start.sh` 确认成功，然后按 Control+C 停止。运行 `python3 mac_background.py install` 安装当前用户的后台服务。卸载使用 `python3 mac_background.py remove`。移动文件或切回手动启动前先卸载。不要同时运行两个服务。

## 第一次使用 AI planner

从 **Tasks** 或 **This week → Study plan** 打开 **AI planner**，先看今天可以做哪件事。你可以查看任务、开始计时、试算成绩和安排复习。这些功能在本地运行，免登录。

1. 需要 AI 时，点 **Connect ChatGPT → Continue with ChatGPT**，在 OpenAI 页面确认授权。是否可用取决于账号、工作区和开放范围。直接授权无需另装 Codex 或填写 API Key，会使用你的套餐额度或允许使用的点数。点 **Manage usage** 查看用量。Nortivation 不能读取你的 ChatGPT 历史对话。
2. **Ask about my week** 可询问今天先做什么。默认勾选本周信息，最多包含 20 个任务名、截止日期和忙碌时间。发送前查看预览，可取消勾选。追问时会带上当前标签页的最近三轮对话，点 **Clear chat** 清除。学习偏好可单独勾选。
3. 打开 **Notes & flashcards**、**Practice quiz** 或 **Mistake review**，粘贴文字或选择带文字层的 PDF。核对预览再发送。保存的卡片可以在 **Saved decks** 中复习、标记或删除。
4. **Syllabus** 提取考核项目、占比和日期，并显示引文。逐条核实后再保存。默认截止时间为晚上 11:59，请按原文调整。点 **Review last syllabus** 回到刚才的大纲。**Other timetable** 先展示可编辑的课表，确认后才替换。
5. 七天计划建议单独使用时间段、预算和编号，任务标题留在本地。可复制提示词，也可以使用已授权的套餐。已有 Codex CLI 的用户仍可用自己的登录手动请求。AI 建议不会自动覆盖日历。

## 本地复习和成绩试算

- 在 **Exam plan** 填写课程和考试日期，选择提前 7、14 或 30 天。先预览再添加，跳过已过日期。相同阶段不会重复添加。
- **Edit grades** 填写已评分部分的加权平均分、已评分占比、剩余部分预计分、目标和学分。成绩按学期保存在本地。GPA 按[多大本科示例分档](https://engineering.calendar.utoronto.ca/sites/default/files/PDFs/Engineering-2026-2027.pdf#page=139)加权估算。实际结果请核对院系规则、期末最低分及取整要求。

## 可选的 Autopilot

所有开关默认关闭。保持电脑唤醒并运行 Nortivation。

- **Review Quercus updates with ChatGPT** 需要已授权的套餐、课程更新权限和匹配的课表。启用后会发送未来 14 天匹配课程的短摘录和日期，以及近期公告。首次检查会包含已有的匹配内容。每个校园日默认最多 3 次，可调为 1 到 8 次，每次最多 8 条。手动请求另计。请先确认学校允许分享这些资料。自动清理可能遗漏个人信息。核对原文后再决定是否添加任务或调整出勤。AI 不会替你交作业或取消上课。
- **Use estimated effort** 根据专注历史和任务类型补充缺失的工时。**Adjust study blocks automatically** 只调整已生成的本周未来学习块，保留手动安排和已过去的学习块，计时过程中暂缓调整。
- 早报在 07:00 至 13:00、晚报在 19:00 至午夜、周报在周日 17:00 至午夜各生成一次，按校园时区计算。默认只在通知中心查看，需要邮件时再勾选发送并连接邮箱。报告不消耗 AI 额度。

## 开源前

上传解压后的项目源码即可。原始课表、私人日历链接、`.env`、虚拟环境、导出文件和 `~/.nortivation` 中的数据库都不能上传。账户令牌与数据保存在本机 SQLite，未单独加密。仅限可信的个人电脑。更详细的接入限制、排错与数据清除方法见 [README](README.md) 和 [安全说明](SECURITY.md)。
