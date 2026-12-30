# Floating Focus Timer · v0.17.1

**Today → Focus timer → Open floating timer**. Choose a task or leave **General study** selected. Click the small window icon next to **History**. Press **Start** in either window. The timer is ready to use with no extensions, sign-in or additional services.

![Full timer with task and course](images/floating.png) ![Compact mode](images/compact.png)

### While studying

- Drag the desktop panel by the background. For browser picture-in-picture, drag the browser's title bar. Use the small rectangle to switch to **Compact mode**, then the corner icon to expand.
- **Pause** saves the current interval. **Resume** keeps its session ID. **Finish** saves any running interval, ends the session and returns the display to zero. Finishing while paused never adds the same interval twice.
- **Reset** asks for a second click within four seconds. It discards the currently running interval. Any interval already saved by Pause or Finish remains in **History**. To correct an interval, use **Today → History**. Expand **Time studied by course** for saved course totals.
- **×** closes only the floating view. The session continues across page changes, restarts and sleep. Pause before leaving your desk. Use **Open floating timer** to return to the same session. Select the arrow to return to the planner.
- To change the current task, finish first or use the task's focus action and confirm the switch. The timer never silently reassigns a running interval to a different course.

![Native timer over another application in the Linux test desktop](images/native-switch.png)

### Settings → Floating Timer

| Control | Default | Effect |
| --- | --- | --- |
| Enable floating timer | On | Show the button on Today. Switching it off closes the extra view and leaves the session running. |
| Auto-open when focus starts | Off | Ask to open as part of your Start click. Some browsers restrict automatic opening. |
| Always on top | On | Desktop only. Ask the window manager to keep the panel above normal windows. |
| Remember window position | On | Desktop only. Restore the last position inside the available screen. |
| Compact mode | Off | Use the smaller layout. The layout choice also saves the window size. |
| Show current task | On | Show the task title in full mode. Turn off before sharing your screen if needed. |
| Show current course | On | Show the course in full mode. |

### Which window will I get?

The installed desktop app uses a native window. You can minimize the controller or close the planner tab. **Quit** closes the native window and server. Your active timer remains saved. Browser-only use requires an open planner tab for its picture-in-picture window. Changing tabs is fine. Closing or reloading the opener closes the window. Reopen it from Today.

When picture-in-picture is unavailable or denied, a draggable panel says **In this tab only**. It cannot stay above other applications. Browser-controlled windows can have a minimum width or keep their last dimensions. Exclusive full-screen apps, virtual desktops, macOS Spaces, secure system prompts and some Linux compositors can override pinning or placement. See the [platform notes and tests](floating-verification.md) and [Linux package guide](linux.md).

### 中文快速上手

1. 在 **Today** 选任务，或保留 **General study**。点 **History** 旁边的小窗图标，点 **Start** 开始。无需安装插件。
2. 拖动空白处移动桌面小窗。点小矩形切换极简模式，点四角图标展开。网页画中画可拖动浏览器标题栏。
3. **Pause** 会保存这一段，**Resume** 接着计时，**Finish** 保存并结束。**Reset** 需要在四秒内再次确认，只丢弃当前尚未保存的部分。点 **History** 可查看、修改已保存的时长或展开课程统计。
4. 关小窗不停止计时。离开电脑或准备合盖时请点 **Pause**，否则会和以前一样计入休眠时间。
5. 想在每次开始专注时自动打开，进入 **Settings → Floating Timer**，勾选 **Auto-open when focus starts**。分享屏幕前可以取消勾选任务和课程名称。
6. 安装版可最小化主窗口。网页版请保持原标签页打开。看到 **In this tab only** 表示当前只能在本页使用，无法跨应用置顶。
