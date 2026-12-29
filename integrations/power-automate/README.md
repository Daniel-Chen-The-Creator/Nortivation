# Outlook → OneDrive → Nortivation

用学校账号在 [Power Automate](https://make.powerautomate.com/) 导入一次。之后，云端流程会把符合条件的收件箱新邮件存成 `.eml`，Nortivation 桌面版 v0.14.0 及以上版本会读取本地同步目录。无需 Python、后台脚本或给 Nortivation 注册 Microsoft 应用。学校仍须允许使用这些连接器、导入流程和在本地保存邮件。

## 直接从 Nortivation 配置

**v0.16.0 快速设置**　如果已有正常运行的流程，请继续使用原来的流程。首次使用按下面三步操作。

1. 打开 **Settings → Outlook · Course mail → Quick setup · 快速设置**，在学校 OneDrive 里选择或新建一个未共享的专用文件夹。电脑需安装 OneDrive 并同步此目录。
2. 选邮件范围，点 **继续前往微软**。常见目录自动识别，选择全部发件人时无需填写地址。流程只把 Outlook 标记为无附件的收件箱新邮件原件保存到 OneDrive，包括符合条件的私人邮件。请遵守学校规定。
3. 在独立的 Edge 或 Chrome 窗口登录，助手会在识别到的微软导入页选好流程包。如有提示，给 **Office 365 Outlook** 和 **OneDrive for Business** 选择相同的学校账号，分别点 **Save**。保留 **Create as new**，点一次 **Import**，确认流程已开启。

导入以微软页面为准。文件同步到电脑后，打开 **Notifications → Review** 核对建议。本机检查从第 2 步开始，包括目录中的已有邮件。助手窗口最多保留 15 分钟。完成前请保留设置对话框。停止云端导出需要在 Power Automate 中关闭流程。

## 手动设置和备用下载

如果打不开辅助窗口或网页布局改变，可以保存配置好的 ZIP 手动上传。也可以在 **Settings → Outlook · Course mail → 更多选项** 点 **中文配置** 或 **Set up Power Automate**。v0.15.0 的入口直接显示在 Outlook 卡片中。切换语言会保留已填内容。选择 **下载流程 ZIP** 可生成已填好目录和发件人的 Legacy 包。展开 **通用模板 · Legacy 和 Solutions** 可下载两个原始包。**保存离线配置工具 (.html)** 只保留初始语言，另存的工具不会包含你填写的目录和发件人。

已有流程无需重新导入。若上次已选过文件夹，可在同一页面进入 **管理文件夹**。更换云端路径时，先检查 Power Automate 中的保存位置，再选择与其对应的本机目录。

## 选择一个入口

| 适用情况 | 在 GitHub 下载 | 怎么用 |
| --- | --- | --- |
| 只想保存指定发件人的邮件，或想自选目录 | **[离线双语配置页](Nortivation-Power-Automate.html)** | 下载到电脑，用浏览器打开，填好目录和教师邮箱，生成 Legacy ZIP。 |
| 接收所有发件人的邮件，使用 `/Nortivation-Inbox` | [通用 Legacy ZIP](Nortivation-Outlook-OneDrive.zip) | 从 **My flows → Import → Import Package (Legacy)** 直接导入。 |
| 学校只允许 Solutions，且有可用的个人 Dataverse 环境 | [通用 Solutions ZIP](Nortivation-Outlook-OneDrive-Solution.zip) | 从 **Solutions → Import solution** 导入，按提示填写云端目录路径。 |

在 GitHub 文件页点 **Download raw file**。ZIP 保持压缩格式。只导入一个包，避免一封邮件产生多份副本。离线配置页在浏览器内生成 ZIP，不要求登录、输入密码或读取本地文件。自定义 ZIP 含填写的地址和目录，请勿上传到公开仓库。

**先确认范围。** 通用 ZIP 默认不限发件人。两种格式只处理启用后进入 Inbox 且 Outlook 明确标为没有附件的新邮件，不回填历史邮件。保存的是完整邮件，可能含正文、收件人、邮件头和内嵌图片。请使用未共享的学校 OneDrive 专用目录。Nortivation 的本地筛选无法阻止云端保存邮件。只想同步课程通知时，请在导入前用配置页限定发件人。

## 首次使用

1. 在学校 OneDrive 根目录创建私人文件夹 `Nortivation-Inbox`。自定义路径例如 `/课程/通知`，请先在 OneDrive 建好对应目录。路径从网盘根目录算起，不能填共享链接、Finder 路径或 `C:\` 路径。
2. 登录学校账号，在正确的 Power Automate 环境中导入。
   - **Legacy** · 点击 **My flows → Import → Import Package (Legacy) → Upload**，选刚下载的 ZIP。选 **Create as new**。在 **Related Resources** 逐个绑定 **Office 365 Outlook** 和 **OneDrive for Business**。如果还没有连接，按提示新增连接后刷新并选择。确认两者均属于同一个学校账号，再点 **Import**。这个导入页没有目录选择器。要在云端改目录，先停用流程，再打开 **Edit → Without attachments → True → Create file → Folder Path** 选择文件夹并保存。
   - **Solutions** · 点击 **Solutions → Import solution → Browse**，选择带 `-Solution` 的 ZIP，绑定两个连接。在 **Nortivation OneDrive folder** 填写云端目录路径。若界面没有提示，请在解决方案中检查该环境变量的当前值。此包为可编辑的非托管解决方案，初始状态设为关闭。启用前先检查触发器的 **From** 字段。环境里若已有同名解决方案或别人的连接，请停止并联系学校管理员，避免覆盖共享配置。
3. 检查流程 **Nortivation - Outlook to OneDrive**。如果学校邮箱规则会将邮件移出 Inbox，在触发器 **When a new email arrives (V3)** 中选择实际收件目录。**From** 可填教师或助教的完整邮箱，多个地址用英文分号隔开。保存后确认流程已开启。
4. 在电脑上用 OneDrive 客户端同步同一文件夹，右键选“始终保留在此设备上”。快速设置已连接文件夹时跳过此步。否则打开 **Nortivation → Settings → Outlook · Course mail → Other options → Choose OneDrive folder**，选择本地同步目录，确认 **Start folder sync**。以后会记住该选择。
5. 用允许的地址给自己发一封不含附件和敏感信息的测试邮件。主题可用 `[ABC123] Assignment 99`，正文可用 `Assignment 99 is due tomorrow at 5 pm.`。依次检查流程运行历史、云端和本地目录里的 `.eml`、**Notifications → Review**。测试后把 **From** 改为实际需要的发件人。只有你确认采纳后，建议才会加入计划。

## 排查与停止

- **导入入口不可用** · Legacy 导入需要目标环境的 Environment Maker 权限。学校开启默认解决方案后，Legacy 可能不可用。Solutions 还需要 Dataverse 和相应的导入权限。若学校限制这两个入口或连接器，请联系学校 IT。模板无法为用户批准权限。
- **没看到文件** · 检查触发器的目录、发件人和附件标记，确认两个连接属于同一个账号。受保护或超出连接器限制的邮件可能被跳过。检查 **Create file** 的路径和 OneDrive 同步状态。
- **有文件但没有提醒** · 应用运行且电脑唤醒时约每 20 秒检查一次，也可点 **Check now**。只读取所选目录顶层、能离线访问且符合大小限制的 `.eml`。普通邮件可能没有可提取的事项。详见[导入限制和排查表](../../docs/outlook.md#onedrive-folder-sync)。
- **停止或撤销** · 在 Power Automate 关闭该流程，再按需在 Nortivation 中 **Pause folder** 或 **Manage folder → Disconnect folder**。断开只清除本机连接和相关邮件记录，已采纳任务和已有文件保留。按学校政策单独管理 OneDrive 中的副本。

## English quick start

**Desktop v0.16.0**. Open **Settings → Outlook · Course mail → Quick setup**. Pick a dedicated private folder synced from your school OneDrive, choose which new mail to save and continue. The app starts local checks including existing files. Sign in to your school account in the separate Edge or Chrome window. On a recognized Microsoft import page the assistant attaches the flow package. Keep **Create as new**, bind both connections to the same school account if prompted, and select **Import** yourself. Verify the flow is on. Keep the dialog open until finished. The window closes after 15 minutes. See [Quick setup](../../docs/outlook.md#quick-setup) for permissions and recovery.

For manual setup expand **Other options → Set up Power Automate**. In v0.15.0 the tool appears directly on the Outlook card. Choose English or Chinese, enter the private school OneDrive path and allowed senders, then select **Download flow ZIP**. Use **Save offline tool (.html)** for a clean copy in the current language. Existing users can keep their flow and folder connection.

[Download the offline bilingual setup page](Nortivation-Power-Automate.html) for sender filters and a custom path, or choose **one** of the two general packages above. Both general ZIPs accept all senders. Only new Inbox items explicitly reported to have no attachments pass the condition. Full EML exports can contain sensitive headers, recipients and inline images. Use an approved private school folder.

1. Create `/Nortivation-Inbox` in school OneDrive. Import the Legacy ZIP as **Create as new** in **My flows → Import → Import Package (Legacy)**. For a suitable Dataverse environment, use the separate **Solutions** ZIP and enter the required folder path. Avoid updating an existing shared solution.
2. Sign in to **Office 365 Outlook** and **OneDrive for Business** with the same school account. Review the **From** filter and destination before enabling. If you need a restricted trial, set your own address in the offline page before importing the Legacy ZIP.
3. Keep the synced folder available offline. [Connect Nortivation to the local folder and verify a test message](../../docs/outlook.md#connect-once-on-this-computer). Turn off the cloud flow separately to stop exports.

## Maintenance and checks

The desktop form and offline HTML share `nortivation/web/power-automate.js` and `nortivation/web/power-automate.css`. Regenerate the HTML with `python integrations/power-automate/build_legacy.py` after changing these files or the standalone shell `offline.html.in`. The desktop installer includes only the two reviewed ZIPs and the generated tool from this directory.

Quick setup separately builds the custom ZIP in `nortivation/flow_setup.py`. After changing the Legacy archive, review every action, trigger, connection reference and manifest before updating `TEMPLATE_SHA`. The helper refuses to upload a different archive. Run the [offline handoff checks](../../CONTRIBUTING.md#reproduce-the-outlook-and-quercus-checks).

The editable flow is in [solution/Workflows](solution/Workflows). Its only connector operations are `OnNewEmailV3`, `ExportEmail_V2` using the triggering message ID, and `CreateFile` using the export's binary body. The filename is a random GUID with the `.eml` extension. The flow requests secure run history for the trigger outputs and both actions. The school controls connection consent, history, permissions, retention and usage limits.

For maintainers, rebuild from the repository root with Microsoft Power Platform CLI and Python 3.11 or later. The configurator and both import packages work without these tools.

```sh
dir=integrations/power-automate
pac solution pack --folder "$dir/solution" --zipfile "$dir/Nortivation-Outlook-OneDrive-Solution.zip" --packagetype Unmanaged
python "$dir/build_legacy.py"
python -m unittest discover -s tests -p test_power_automate.py -v
# Optional offline UI check with Playwright and Chromium
python checks/power_automate.py
```

The checked-in packages contain no school accounts, mail, connection credentials or access tokens. The regular tests compare both archives with the editable flow, check bindings, permitted actions and attachment handling, and verify the offline page's embedded packages. Power Platform CLI can unpack and repack the solution and discover its two connection references and required folder variable. These checks do not establish live tenant acceptance. Verify in an authorized environment with a harmless test message before relying on the flow.

Microsoft documentation covers [non-solution package import](https://learn.microsoft.com/en-us/power-automate/export-import-flow-non-solution), [solution import](https://learn.microsoft.com/en-us/power-automate/import-flow-solution), [Outlook operations](https://learn.microsoft.com/en-us/connectors/office365/) and [OneDrive for Business operations](https://learn.microsoft.com/en-us/connectors/onedriveforbusiness/). For reference, compare the [Microsoft package layout](https://github.com/microsoft/site-admin/tree/59a1e1ee206d7778cf743ec02cb683d7e7afa910/flows/SiteAdminTool) and [Power Platform sample](https://github.com/pnp/powerplatform-samples/tree/aaffbd80bda3c498a059a0249dad788a6e7bb222/samples/mail-archive-pdf).
