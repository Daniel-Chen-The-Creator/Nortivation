// Keep the one-use folder choice and manual recovery download inside this dialog.
export function quickSetup(
  root,
  { folder, language, onLanguage, call, esc, icon, back, refresh },
) {
  const dialog = root.closest("dialog");
  const api = (method, body) => call("power-automate/" + method, body);
  const get = (id) => root.querySelector("#" + id);
  const visible = () => !ended && dialog.open && root.isConnected;
  let zh = language.startsWith("zh");
  const t = (en, cn) => (zh ? cn : en);
  let choice,
    job,
    poll,
    switching = false,
    local = folder,
    ended = false;
  const close = (id) => api("close", { id }).catch(() => {});
  function dispose() {
    if (ended) return;
    ended = true;
    window.removeEventListener("pagehide", dispose);
    clearTimeout(poll);
    if (job?.active) close(job.id);
    root.replaceChildren();
    choice = job = null;
  }
  function finish() {
    dispose();
    back();
  }
  function update(next) {
    if (ended) return;
    local = next;
    const status = get("quickLocal");
    if (!status || !job) return;
    let message;
    if (!local || local.version !== job.version)
      message = t("Checking the local folder…", "正在核对本机文件夹…");
    else if (local.paused)
      message = t(
        "Local checks are paused. Resume in Settings when ready.",
        "本机检查已暂停。准备好后请回到设置恢复。",
      );
    else if (local.issue || local.unreadable)
      message = t(
        "Check that OneDrive files are available on this computer.",
        "请确认 OneDrive 文件可以在本机打开。",
      );
    else if (local.files)
      message = t(
        `${local.files} .eml ${local.files === 1 ? "file" : "files"} on this computer. See Notifications → Review for suggestions.`,
        `本机已发现 ${local.files} 个 .eml 文件。可在 Notifications → Review 核对建议。`,
      );
    else
      message = t(
        "Waiting for the first .eml file on this computer. No further setup here.",
        "本机在等待第一封邮件，无需再次设置。",
      );
    if (status.textContent !== message) status.textContent = message;
    status.classList.toggle(
      "hasFiles",
      !!(
        local?.version === job.version &&
        local.files &&
        !local.paused &&
        !local.issue &&
        !local.unreadable
      ),
    );
  }
  function show(body) {
    root.lang = zh ? "zh-Hans" : "en";
    root.innerHTML = `
      <div class="row between wrap quickHead">
        <b>${t("Quick setup", "快速设置")}</b>
        <button class="text" type="button" id="quickLanguage">${t("中文", "English")}</button>
      </div>${body}`;
    get("quickLanguage").onclick = () => {
      zh = !zh;
      onLanguage(zh ? "zh-Hans" : "en");
      if (job) progress();
      else if (choice) confirmFolder();
      else picking();
      get("quickLanguage").focus({ preventScroll: true });
    };
    const backButton = get("quickBack");
    if (backButton) backButton.onclick = finish;
  }
  const cancel = () =>
    `<button type="button" id="quickBack" class="text">${t("Back to settings", "返回设置")}</button>`;
  function picking() {
    show(
      `<p role="status">${
        folder.enabled
          ? t(
              "Checking your existing OneDrive folder…",
              "正在检查已选的文件夹…",
            )
          : t(
              "Choose a private folder in your school OneDrive in the desktop window. Create one there if needed.",
              "请在弹出的窗口中，选择或新建学校 OneDrive 中未共享的专用文件夹。",
            )
      }</p>${cancel()}`,
    );
  }
  function failed(message) {
    show(`<p class="quickWarning" role="alert">${esc(message)}</p><div class="row wrap">
      <button class="primary" id="quickRetry" type="button">${t("Choose again", "重新选择")}</button>${cancel()}</div>`);
    get("quickRetry").onclick = pick;
    get("quickLanguage").hidden = true;
  }
  async function pick() {
    choice = null;
    picking();
    try {
      const result = await api("pick", { version: folder.version });
      if (!visible()) return;
      if (!result) return finish();
      choice = result;
      confirmFolder();
    } catch {
      if (visible())
        failed(
          t(
            "Choose a private subfolder inside your school OneDrive. Keep it available offline.",
            "请选择学校 OneDrive 里的私人子文件夹，并确保电脑可以离线打开它。",
          ),
        );
    }
  }
  function confirmFolder() {
    const oldPath = get("quickPath")?.value;
    const scope = root.querySelector("input[name=scope]:checked")?.value;
    const senders = get("quickSenders")?.value;
    show(`<div class="quickFolder">
        ${icon("folder")}<div><small>${t("School OneDrive", "学校 OneDrive")}</small>
        <b>${esc(choice.cloudPath || choice.name)}</b></div>
        ${!choice.existing ? `<button class="text" id="quickChange" type="button">${t("Change", "更换")}</button>` : ""}
      </div>
      ${choice.existing ? `<p class="quickWarning">${t("If a flow is already saving mail here, keep it. Importing again can create duplicates.", "如果已有流程往这里保存邮件，直接返回即可。重复导入可能会保存两份邮件。")}</p>` : ""}
      <form id="quickMail" autocomplete="off" novalidate>
        ${
          !choice.cloudPath
            ? `<label>${t("Where is this folder in OneDrive?", "这个文件夹在 OneDrive 的什么位置？")}
          <input id="quickPath" autocomplete="off" spellcheck="false" maxlength="350" placeholder="/Courses/Mail">
          <small>${t("We couldn’t detect the sync root. Enter its path from the top of OneDrive, ending in the selected folder name.", "未识别出同步位置。请填从网盘根目录开始的路径，最后一项是所选文件夹名。")}</small>
        </label>`
            : ""
        }
        <fieldset class="quickScope">
          <legend>${t("Which new emails should be saved?", "要保存哪些新邮件？")}</legend>
          <label><input type="radio" name="scope" value="all">${t("All new Inbox mail without attachments", "收件箱中所有无附件的新邮件")}</label>
          <label><input type="radio" name="scope" value="selected">${t("Only attachment-free mail from selected senders", "仅指定发件人的无附件新邮件")}</label>
          <textarea hidden id="quickSenders" rows="2" spellcheck="false" aria-label="${t("Sender addresses", "发件人邮箱")}" placeholder="${t("One email address per line", "每行填写一个邮箱地址")}"></textarea>
        </fieldset>
        <p class="quickWarning" id="allNotice" hidden>${t("Includes private mail. Use an unshared folder and follow school policy.", "也会保存私人邮件。请使用未共享目录，并遵守学校规定。")}</p>
        <p class="quickNote">${t("Sign in and confirm in the new Edge or Chrome window. We’ll upload your settings to Microsoft. OneDrive will save full messages.", "在新开的 Edge 或 Chrome 窗口登录并确认。助手会把设置上传给微软，OneDrive 将保存邮件原件。")}</p>
        <small>${
          folder.enabled
            ? folder.paused
              ? t("Local checks will stay paused.", "本机检查将保持暂停。")
              : t(
                  "Your current folder and filters will stay in place.",
                  "本机目录和筛选规则保持不变。",
                )
            : t(
                "Continuing starts local checks of .eml files in this folder, including existing files.",
                "继续后，本机会开始检查此文件夹里的 .eml 邮件，包括已有文件。",
              )
        }</small>
        <p class="quickWarning" id="quickError" hidden role="alert"></p>
        <button type="submit" class="primary" id="quickContinue" disabled>${t("Continue to Microsoft", "继续前往微软") + icon("external")}</button>
      </form>`);
    const path = get("quickPath");
    const form = get("quickMail");
    const addresses = get("quickSenders");
    const submit = get("quickContinue");
    if (path) path.value = oldPath || "";
    if (scope) form.elements.scope.value = scope;
    if (senders) addresses.value = senders;
    if (get("quickChange")) get("quickChange").onclick = pick;
    const update = () => {
      const value = form.elements.scope.value;
      addresses.hidden = value !== "selected";
      get("allNotice").hidden = value !== "all";
      get("quickError").hidden = true;
      submit.disabled =
        !value ||
        (path && !path.value.trim()) ||
        (!addresses.hidden && !addresses.value.trim());
    };
    form.oninput = update;
    update();
    function error(field, text) {
      get("quickError").textContent = text;
      get("quickError").hidden = false;
      field.focus();
    }
    form.onsubmit = async (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (submit.disabled) return;
      const cloudPath = choice.cloudPath || path.value.trim();
      if (
        path &&
        (!cloudPath.startsWith("/") ||
          cloudPath.split("/").pop().normalize() !== choice.name.normalize())
      )
        return error(
          path,
          t(
            "Use the selected folder’s OneDrive path, for example /Courses/Mail.",
            "请输入所选文件夹在 OneDrive 的路径，例如 /课程/通知。",
          ),
        );
      const all = form.elements.scope.value === "all";
      const senders = all
        ? []
        : [
            ...new Set(
              addresses.value
                .split(/[;\n；]/)
                .map((a) => a.trim().toLowerCase())
                .filter(Boolean),
            ),
          ];
      if (
        !all &&
        (!senders.length ||
          senders.length > 40 ||
          senders.some((a) => !validAddress(a)))
      )
        return error(
          addresses,
          t(
            "Use up to 40 full addresses, one per line.",
            "请填完整的邮箱地址，每行一个，最多 40 个。",
          ),
        );
      root
        .querySelectorAll("input,textarea,button")
        .forEach((b) => (b.disabled = true));
      submit.textContent = t("Opening…", "正在打开…");
      try {
        const result = await api("start", {
          version: folder.version,
          selection: choice.selection,
          cloudPath,
          senders,
          scope: all ? "all" : "selected",
          confirm: true,
          confirmAll: all,
        });
        refresh(false).catch(() => {});
        if (!visible()) {
          if (result.active) close(result.id);
          return;
        }
        job = result;
        choice = null;
        progress();
        if (job.active) poll = setTimeout(check, 900);
      } catch {
        if (visible())
          failed(
            t(
              "Check the folder path and close any earlier setup window. Reopen Settings if the folder changed.",
              "请核对目录，关闭之前的辅助窗口后重试。如果目录已变更，请重新打开设置。",
            ),
          );
      }
    };
  }
  async function check() {
    if (!visible()) return dispose();
    if (switching) return;
    try {
      const current = await api("status", { id: job.id });
      if (!visible()) return dispose();
      if (switching) return;
      if (job.status !== current.status || job.active !== current.active) {
        Object.assign(job, current);
        progress();
        if (["review", "handedOff"].includes(job.status))
          refresh(false).catch(() => {});
      }
      if (job.active) poll = setTimeout(check, 1200);
    } catch {
      if (!visible()) return dispose();
      if (switching) return;
      // Never suggest a second upload while a previous one may be in progress.
      job.status = "interrupted";
      progress();
      poll = setTimeout(check, 3500);
    }
  }
  function save() {
    const bytes = Uint8Array.from(atob(job.fallback), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(
      new Blob([bytes], { type: "application/zip" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "Nortivation-Outlook-OneDrive-Custom.zip";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  function progress() {
    const state = job.status;
    const sent = state === "review" || state === "handedOff";
    const fallback = ["unavailable", "closed", "manual", "expired"].includes(
      state,
    );
    const stopped = state === "cancelled" || state === "interrupted";
    const headline = {
      opening: t(
        "Opening a separate browser window…",
        "正在打开独立浏览器窗口…",
      ),
      signin: t("Sign in with your school account", "在新窗口登录学校账号"),
      navigate: t(
        "Open the import page in that window",
        "请在新窗口打开导入页",
      ),
      sending: t("Passing the file to Microsoft…", "正在把文件交给微软…"),
      review: t("Confirm in the Microsoft window", "请在微软窗口确认导入"),
      handedOff: t("Check your flow in Microsoft", "请确认微软中的流程已开启"),
      expired: t("The setup window timed out", "辅助窗口已超时"),
      closed: t("The window was closed", "辅助窗口已关闭"),
      cancelled: t("Setup stopped", "辅助导入已停止"),
      interrupted: t(
        "Reconnecting to Nortivation…",
        "正在重新连接 Nortivation…",
      ),
      manual: t("Continue with a manual upload", "请改用手动上传"),
      unavailable: t("Couldn’t open Edge or Chrome", "未能打开 Edge 或 Chrome"),
    }[state];
    show(`<div class="quickStage" role="status"><b>${headline}</b>
        ${state === "navigate" ? "<p>My flows → Import → Import Package (Legacy)</p>" : ""}
        ${sent ? `<p>${t("The file was handed to the page. This alone doesn’t confirm import.", "文件已交给网页，是否导入成功请以微软页面为准。")}</p>` : ""}
        ${!sent && !fallback && !stopped ? `<p>${t("Sign in only on Microsoft or your school’s page. We’ll attach the file for you.", "仅在微软或学校页面完成登录，助手会自动选择文件。")}</p>` : ""}
        ${stopped ? `<p>${t("Check the folder in Settings and the flow in Power Automate before retrying.", "重试前，请先核对设置中的目录和 Power Automate 中的流程。")}</p>` : ""}
      </div>
      ${
        fallback
          ? `<p>${t("Check for an existing flow first. If needed, download the prepared file and upload it on Microsoft’s page without unzipping.", "请先检查是否已有流程。如需手动导入，下载已配置好的文件，直接上传到微软页面，无需解压。")}</p>
        <div class="row wrap"><button type="button" id="quickSave" class="outline">${icon("download") + t("Save flow ZIP", "下载流程包")}</button>
          <a target="_blank" rel="noopener noreferrer" href="https://make.powerautomate.com/manage/flows/import">${t("Open Microsoft", "打开微软")} ↗</a></div>
        <small>${t("This file contains your settings. Keep it private. If your school blocks imports, contact IT.", "文件含个人设置，请妥善保管。若学校禁止导入，请联系学校 IT。")}</small>`
          : ""
      }
      ${
        state === "review" || fallback
          ? `<ol class="quickSteps">
        <li>${t("If asked, choose the same school account for <b>Office 365 Outlook</b> and <b>OneDrive for Business</b>. Save each connection.", "如有提示，请为 <b>Office 365 Outlook</b> 和 <b>OneDrive for Business</b> 选择同一学校账号，分别点 <b>Save</b>。")}</li>
        <li>${t("Use <b>Create as new</b>. Select <b>Import</b> once and check that the flow is on.", "保留 <b>Create as new</b>（新建），点一次 <b>Import</b>（导入），确认流程已开启。")}</li></ol>
        <details><summary>${t("Import unavailable?", "无法点击 Import？")}</summary><p>${t("Check both connections under Related Resources. Your school must allow package imports and both connectors. If school policy blocks them, ask IT.", "检查 Related Resources 中的两项连接是否都已保存。学校需要允许导入和使用这两项连接，若被限制请联系学校 IT。")}</p></details>`
          : ""
      }
      ${!stopped && (sent || fallback) ? '<p class="quickNote" id="quickLocal" role="status"></p>' : ""}
      ${job.active ? `<small>${t("Keep this dialog open. Closing it or reaching 15 minutes ends the helper window. Only Power Automate can stop a cloud flow.", "请保留此窗口。关闭它或满 15 分钟会结束辅助窗口。要停止云端保存，请在 Power Automate 关闭流程。")}</small>` : ""}
      <button id="quickBack" type="button" class="outline">${job.active ? t("Close helper and return", "关闭助手并返回") : t("Back to settings", "返回设置")}</button>
      ${["signin", "navigate"].includes(state) ? `<button type="button" id="quickManual" class="text">${t("Having trouble? Switch to manual upload", "遇到问题？改为手动上传")}</button>` : ""}`);
    update(local);
    if (get("quickSave")) get("quickSave").onclick = save;
    if (get("quickManual"))
      get("quickManual").onclick = async () => {
        if (switching) return;
        switching = true;
        clearTimeout(poll);
        get("quickManual").disabled = true;
        const result = await close(job.id);
        if (!visible()) return dispose();
        if (!result) {
          switching = false;
          get("quickManual").disabled = false;
          return check();
        }
        job.status = "manual";
        job.active = false;
        progress();
      };
  }
  window.addEventListener("pagehide", dispose, { once: true });
  pick();
  return { dispose, update };
}

function validAddress(a) {
  return (
    a.length <= 254 &&
    a.split("@")[0].length <= 64 &&
    /^[a-z0-9_+'-]+(?:\.[a-z0-9_+'-]+)*@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(
      a,
    )
  );
}
